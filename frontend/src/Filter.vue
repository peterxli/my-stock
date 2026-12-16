<script setup lang="ts">
import { NSelect } from "naive-ui";
const value = defineModel<string[]>();
defineProps<{ options: Record<string, string>; title: string }>();
defineEmits(["apply"]);
</script>
<template>
  <NSelect
    size="small"
    style="min-width: 132px"
    multiple
    clearable
    :max-tag-count="1"
    :placeholder="title"
    :aria-label="title"
    :value="value ?? []"
    :options="
      Object.entries(options).map(([value, label]) => ({ value, label }))
    "
    @update:value="
      value = $event;
      $emit('apply');
    "
  />
</template>
