<script setup lang="ts">
const page = defineModel<number>("page", { required: true }),
  size = defineModel<50 | 200>("size", { required: true });
defineProps<{ pages: number; total: number; visible?: number }>();
</script>
<template>
  <div class="row mt-3 pager">
    <small v-if="visible != null"
      >本页共 {{ visible }} 条<span v-if="pages > 1">
        · 含观察股检索总数 {{ total }}</span
      ></small
    ><small v-else>共 {{ total }} 条</small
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
<style scoped>
@media (max-width: 480px) {
  .pager {
    gap: 6px;
  }
  .pager small {
    flex-basis: 100%;
  }
  .pager input.short {
    width: 52px;
    padding-inline: 5px;
  }
}
</style>
