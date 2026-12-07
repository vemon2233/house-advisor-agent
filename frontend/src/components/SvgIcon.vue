<script setup>
defineProps({ name: { type: String, required: true } })
</script>

<template>
  <svg class="ico" width="20" height="20" aria-hidden="true">
    <use :href="`#i-${name}`" />
  </svg>
</template>
