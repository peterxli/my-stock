import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";
export default defineConfig({
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("/node_modules/zrender/")) return "canvas";
        },
      },
    },
  },
  plugins: [vue()],
  server: { proxy: { "/api": "http://127.0.0.1:8686" } },
});
