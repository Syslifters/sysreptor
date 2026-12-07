import { cpSync } from 'node:fs';
import { resolve } from 'node:path';
import { defineConfig, type Plugin } from 'vite';

function pdfjsLicenses(): Plugin {
  return {
    name: 'pdfjs-licenses',
    closeBundle() {
      cpSync(
        resolve(import.meta.dirname, 'licenses/pdfjs'),
        resolve(import.meta.dirname, 'dist/licenses/pdfjs'),
        { recursive: true },
      );
    },
  };
}

export default defineConfig({
  root: resolve(import.meta.dirname, 'src'),
  base: './', // Use relative paths
  resolve: {
    alias: [
      // Replace spinner SVGs
      { find: /^.*altText_spinner\.svg$/, replacement: resolve(import.meta.dirname, 'src/spinner.svg') },
    ],
  },
  plugins: [pdfjsLicenses()],
  build: {
    sourcemap: true,
    outDir: '../dist',
    emptyOutDir: true,
    minify: 'terser',
    cssMinify: false,
    terserOptions: {
      format: {
        comments: /@licstart|@licend/,
      },
    },
    rolldownOptions: {
      input: {
        viewer: resolve(import.meta.dirname, 'src/viewer.html'),
      },
      output: {
        comments: true,
      },
    },
    chunkSizeWarningLimit: 2000,
  },
  worker: {
    rolldownOptions: {
      output: {
        comments: true,
      },
    },
  },
});
