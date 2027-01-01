import { defineConfig } from 'vite';

export default defineConfig({
  base: './',
  build: {
    target: 'es2022',
    sourcemap: true,
    chunkSizeWarningLimit: 900,
    rollupOptions: {
      output: {
        manualChunks: {
          repertoire: ['./src/engine/upstream/repertoire-3d.json'],
          forms: [
            './src/engine/upstream/genie-forms.json',
            './src/engine/upstream/phone-forms.json',
            './src/engine/upstream/shapes.json',
          ],
        },
      },
    },
  },
  server: {
    host: true,
    port: 5178,
  },
});
