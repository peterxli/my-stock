import { ref, computed, watch } from "vue";
import { resource } from "./api";
export function listing<T>(
  initial: Record<string, string>,
  fetchPage: (
    params: Record<string, string | number> & {
      page: number;
      pageSize: 50 | 200;
    },
  ) => Promise<{ items: T[]; total: number; availableSectors?: string[] }>,
) {
  const draft = ref({ ...initial }),
    headers = ref<Record<string, string[]>>({}),
    query = ref({ ...initial }),
    page = ref(1),
    size = ref<50 | 200>(50);
  const conflict = ref(false);
  function search() {
    const params = { ...draft.value };
    conflict.value = false;
    for (const [k, v] of Object.entries(headers.value)) {
      if (!v.length) continue;
      if (params[k] && !v.includes(params[k])) conflict.value = true;
      params[k] ||= v.join(",");
    }
    page.value = 1;
    query.value = params;
  }
  function reset() {
    draft.value = { ...initial };
    headers.value = {};
    search();
  }
  watch(size, () => (page.value = 1), { flush: "sync" });
  const state = resource(async () =>
    conflict.value
      ? { items: [] as T[], total: 0, availableSectors: [] }
      : fetchPage({ ...query.value, page: page.value, pageSize: size.value }),
  );
  const pages = computed(() =>
    Math.max(1, Math.ceil((state.data.value?.total ?? 0) / size.value)),
  );
  watch(pages, (n) => (page.value = Math.min(n, page.value)));
  return {
    ...state,
    query,
    draft,
    headers,
    search,
    reset,
    page,
    size,
    pages,
    conflict,
  };
}
