# -*- coding: utf-8 -*-
"""构建期源码混淆（分发工单 T-P2）：把 Python 源码里的字符串字面量整体替换为
zlib+base64 编码存储 + 运行时解码调用。产物只进打包暂存树（T-P3 的 staging），
仓库源码保持明文可维护、pytest 照常跑原件。

- 防读对象：exe 内 pyc 的字符串层资产——系统提示词模板（api/agent/prompt._TEMPLATE，
  T-P2 已先迁移为纯文本命名占位符）、安全规则正则与回复模板（api/security.py）、
  各模块 docstring（docstring 描述防御机制，同样属敏感面）。
- 纯机械变换：ast.parse → 替换 Constant(str)（长度≥4）→ ast.unparse 重写。
  跳过一类：类型注解子树（Literal[_d()] 非法——schemas.py 的 Literal 均在注解位，
  已核）。f-string 的静态文本段同样编码（FormattedValue 注入），仅其内部表达式与
  format_spec 不动。
- 等价性回归：tests/test_packaging.py 对 prompt/security 做逐函数输出对拍，
  并断言产物无 ≥4 连续汉字明文。混淆不改任何逻辑分支，只动字面量。
- 已知残留（记档不修）：长度<4 的字面量保持明文（单字域词如「房」）；解码器
  `_d` 本身可见（无妨——它只证明「存在编码」，不泄露内容）；pyc 字节码逻辑
  可被静态阅读（T-P5 质询时已向用户披露为接受面）。

用法（T-P3 构建脚本调用）：
    python packaging/obfuscate.py <staging_src_dir>   # 就地变换目录下全部 .py
    from packaging.obfuscate import obfuscate_source   # 或编程接口：单文件文本进出
"""

import ast
import base64
import sys
import zlib
from pathlib import Path

_MIN_LEN = 4   # 短于此的字面量保持明文（单字/双字域词泄露面可忽略）

_DECODER_SRC = (
    "import base64 as _b64, zlib as _zl\n"
    "\n"
    "\n"
    "def _d(_s):\n"
    "    return _zl.decompress(_b64.b64decode(_s)).decode('utf-8')\n"
)


def _annotation_ids(tree: ast.AST) -> set:
    """收集全部类型注解子树里的节点 id——这些位置的字符串是类型语义
    （Literal["x"]），替换成解码调用会在求值期炸，必须原样保留。"""
    ids = set()

    def take(node):
        if node is not None:
            ids.update(id(n) for n in ast.walk(node))

    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign):
            take(node.annotation)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            a = node.args
            for arg in [*a.posonlyargs, *a.args, *a.kwonlyargs]:
                take(arg.annotation)
            take(a.vararg.annotation if a.vararg else None)
            take(a.kwarg.annotation if a.kwarg else None)
            take(node.returns)
    return ids


class _Obfuscator(ast.NodeTransformer):
    def __init__(self, skip_ids):
        self.skip_ids = skip_ids

    def _encode_call(self, value: str) -> ast.Call:
        blob = base64.b64encode(zlib.compress(value.encode("utf-8"))).decode("ascii")
        return ast.Call(func=ast.Name(id="_d", ctx=ast.Load()),
                        args=[ast.Constant(value=blob)], keywords=[])

    def visit_JoinedStr(self, node):
        # f-string 的**静态文本段**同样编码（canary 包装文案就是从这里漏的）——
        # 段常量 → FormattedValue(_d(...))（conversion=-1 无格式化，str 原样）。
        # 不递归 FormattedValue 内部（表达式与 format_spec 不动）。
        new_values = []
        for part in node.values:
            if isinstance(part, ast.FormattedValue):
                part.value = self.visit(part.value)   # 表达式内的字符串常量同样编码
                new_values.append(part)
            elif (isinstance(part, ast.Constant) and isinstance(part.value, str)
                    and len(part.value) >= _MIN_LEN and id(part) not in self.skip_ids):
                new_values.append(ast.FormattedValue(value=self._encode_call(part.value),
                                                     conversion=-1))
            else:
                new_values.append(part)
        node.values = new_values
        return node

    def visit_Constant(self, node):
        if id(node) in self.skip_ids:
            return node
        v = node.value
        if not isinstance(v, str) or len(v) < _MIN_LEN:
            return node
        return ast.copy_location(self._encode_call(v), node)


def _assert_transform_safe(tree: ast.AST, src_name: str) -> None:
    """构建期护栏（T-P2 自审追加）：「字面量→解码调用」在两类语法位会**运行时**炸
    （编译期不报错），出现即当场拒绝并点名，而不是让产物悄悄坏掉——
    ①模块级类型别名 `X = Literal["a", ...]`（Literal 等只收编译期字面量）；
    ②match 语句的字符串字面量模式（MatchValue 同理）。
    当前全树两处皆无（2026-12-06 已核）；未来新增会被本护栏拦截。"""
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Subscript):
            v = node.value.value
            if isinstance(v, ast.Name) and v.id in (
                    "Literal", "Optional", "Union", "Annotated", "ClassVar", "Final"):
                raise ValueError(
                    f"{src_name}: 模块级类型别名 {v.id}[...] 含字符串——解码调用会破坏"
                    f"字面量约束，请移到注解位或豁免该文件")
        if isinstance(node, ast.Match):
            for sub in ast.walk(node):
                if isinstance(sub, ast.MatchValue) and isinstance(sub.value, ast.Constant):
                    raise ValueError(
                        f"{src_name}: match 语句含字面量模式——解码调用会破坏模式匹配，"
                        f"请改 if/elif 或豁免该文件")


def obfuscate_source(text: str) -> str:
    """单文件文本进出：编码全部 ≥4 字符字符串字面量，头部注入解码器。"""
    tree = ast.parse(text)
    _assert_transform_safe(tree, "<source>")
    new_tree = _Obfuscator(_annotation_ids(tree)).visit(tree)
    ast.fix_missing_locations(new_tree)
    header = ast.parse(_DECODER_SRC)
    new_tree.body = header.body + new_tree.body
    return ast.unparse(new_tree) + "\n"


def obfuscate_tree(root: Path) -> int:
    """就地变换目录下全部 .py（staging 树专用；仓库源码绝不传入）。返回文件数。"""
    n = 0
    for p in sorted(root.rglob("*.py")):
        src = p.read_text(encoding="utf-8")
        p.write_text(obfuscate_source(src), encoding="utf-8")
        n += 1
    return n


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("用法: python packaging/obfuscate.py <staging_src_dir>")
    count = obfuscate_tree(Path(sys.argv[1]))
    print(f"obfuscated {count} files")
