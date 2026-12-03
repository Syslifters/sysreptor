import { createHash } from 'node:crypto';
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

// Plain ring. Replaces pdf.js altText_spinner.svg so that MPL file is not inlined.
const SPINNER_DATA_URI = `data:image/svg+xml,${encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16" fill="none"><circle cx="8" cy="8" r="6" stroke="#000" stroke-width="2" stroke-dasharray="28 10" stroke-linecap="round"/></svg>',
)}`;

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

const MPL_SPINNER_URL = /url\("data:image\/svg\+xml,[^"]*Mozilla%20Public[^"]*"\)/g;

function replaceMplSpinner(): Plugin {
  return {
    name: 'replace-mpl-spinner',
    // Lightning CSS inlines url() before plugin transforms see pdf_viewer.css.
    enforce: 'post',
    generateBundle(_options, bundle) {
      for (const item of Object.values(bundle)) {
        if (item.type !== 'asset' || !item.fileName.endsWith('.css') || typeof item.source !== 'string') {
          continue;
        }
        const source = item.source.replaceAll(MPL_SPINNER_URL, `url("${SPINNER_DATA_URI}")`);
        if (source.includes('Mozilla%20Public') || source.includes('altText_spinner')) {
          this.error('MPL spinner SVG is still present in the viewer CSS');
        }
        if (!source.includes('stroke-dasharray')) {
          this.error('Replacement spinner is missing from the viewer CSS');
        }
        const hash = createHash('sha256').update(source).digest('base64url').slice(0, 8);
        const fileName = item.fileName.replace(/viewer-[^./]+/, `viewer-${hash}`);
        const previousName = item.fileName.split('/').pop() ?? item.fileName;
        const nextName = fileName.split('/').pop() ?? fileName;
        item.source = source;
        item.fileName = fileName;
        if (previousName === nextName) {
          continue;
        }
        for (const other of Object.values(bundle)) {
          if (other === item) {
            continue;
          }
          if (other.type === 'asset' && typeof other.source === 'string') {
            other.source = other.source.replaceAll(previousName, nextName);
          } else if (other.type === 'chunk') {
            other.code = other.code.replaceAll(previousName, nextName);
          }
        }
      }
    },
  };
}

function pdfjsLicenses(): Plugin {
  return {
    name: 'pdfjs-licenses',
    enforce: 'pre',
    transform(code, id) {
      const filename = id.split('?', 1)[0];
      if (filename.endsWith('/src/viewer.css')) {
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
  plugins: [pdfjsLicenses(), replaceMplSpinner()],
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
