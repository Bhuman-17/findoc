import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react(), {
    name: 'findoc-build-receipt',
    generateBundle() {
      const value = process.env.VERCEL_GIT_COMMIT_SHA || '';
      const commit = /^[0-9a-fA-F]{40}$/.test(value) ? value.toLowerCase() : null;
      this.emitFile({ type: 'asset', fileName: 'build.json', source: JSON.stringify({ commit }) });
    },
  }],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
  },
});
