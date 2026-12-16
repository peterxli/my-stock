<script setup lang="ts">
const page = defineModel<number>("page", { required: true }),
  size = defineModel<50 | 200>("size", { required: true });
defineProps<{ pages: number; total: number }>();
</script>
<template>
  <div class="row mt-3">
    <small>共 {{ total }} 条</small
    ><select v-model="size" aria-label="每页条数">
      <option :value="50">50 条</option>
      <option :value="200">200 条</option></select
    ><button :disabled="page <= 1" @click="page--">上页</button
    ><input
      type="number"
      aria-label="跳页"
      class="short"
      min="1"
      :max="pages"
      :value="page"
      @change="
        page = Math.min(
          pages,
          Math.max(
            1,
            Math.floor(+($event.target as HTMLInputElement).value) || 1,
          ),
        )
      "
    />
    / {{ pages }}<button :disabled="page >= pages" @click="page++">下页</button>
  </div>
</template>
