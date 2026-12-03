import { cpSync } from 'node:fs';
import { resolve } from 'node:path';
import { defineConfig, type Plugin } from 'vite';

const packageRoot = import.meta.dirname;

// pdf.js marks this block with @licstart/@licend. The minifier drops it,
// so put it back with Rolldown's postBanner, which runs after minification.
const JS_LICENSE_BANNER = `/**
 * @licstart The following is the entire license notice for the
 * JavaScript code in this page
 *
 * Copyright 2024 Mozilla Foundation
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 * @licend The above is the entire license notice for the
 * JavaScript code in this page
 */`;

// Leading ! keeps the notice through CSS minification.
const CSS_LICENSE_BANNER = `/*! Copyright 2014 Mozilla Foundation
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */`;

function pdfjsLicenses(): Plugin {
  return {
    name: 'pdfjs-licenses',
    transform(code, id) {
      if (id.endsWith('/src/viewer.css')) {
        return { code: `${CSS_LICENSE_BANNER}\n${code}`, map: null };
      }
    },
    closeBundle() {
      cpSync(
        resolve(packageRoot, 'licenses/pdfjs'),
        resolve(packageRoot, 'dist/licenses/pdfjs'),
        { recursive: true },
      );
    },
  };
}

export default defineConfig({
  root: resolve(packageRoot, 'src'),
  base: './', // Use relative paths
  plugins: [pdfjsLicenses()],
  build: {
    sourcemap: true,
    outDir: '../dist',
    emptyOutDir: true,
    rollupOptions: {
      input: {
        viewer: resolve(packageRoot, 'src/viewer.html'),
      },
      output: {
        postBanner: JS_LICENSE_BANNER,
      },
    },
    chunkSizeWarningLimit: 2000,
  },
  worker: {
    rollupOptions: {
      output: {
        postBanner: JS_LICENSE_BANNER,
      },
    },
  },
});
