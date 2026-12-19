import { readFile, writeFile, cp, mkdir, rm } from 'node:fs/promises';
import { resolve } from 'node:path';

const root = resolve(import.meta.dirname, '..');
const output = resolve(root, 'www');
const files = ['orbit.svg','interface.css','night.css','local-math.js','network.js','exam.js','studio.css','index.html', 'app.js', 'geometry3d.js', 'geokernel.js', 'grader.js', 'latex.js', 'mobile-bridge.js', 'supabase-config.js', 'auth.js'];

await rm(output, { recursive: true, force: true });
await mkdir(output, { recursive: true });
for (const file of files) await cp(resolve(root, file), resolve(output, file));
await mkdir(resolve(output, 'vendor'), { recursive: true });
await cp(resolve(root, 'node_modules/@capacitor/core/dist/index.js'), resolve(output, 'vendor/capacitor-core.js'));
await cp(resolve(root, 'node_modules/three/build'), resolve(output, 'vendor/three/build'), { recursive: true });
await cp(resolve(root, 'node_modules/three/examples/jsm'), resolve(output, 'vendor/three/addons'), { recursive: true });
await cp(resolve(root, 'node_modules/katex/dist/katex.min.css'), resolve(output, 'vendor/katex.min.css'));
await cp(resolve(root, 'node_modules/katex/dist/katex.min.js'), resolve(output, 'vendor/katex.min.js'));
await cp(resolve(root, 'node_modules/katex/dist/fonts'), resolve(output, 'vendor/fonts'), { recursive: true });
await cp(resolve(root, 'node_modules/mathjax/es5'), resolve(output, 'vendor/mathjax'), { recursive: true });
await cp(resolve(root, 'node_modules/@supabase/supabase-js/dist/umd/supabase.js'), resolve(output, 'vendor/supabase.js'));
const html = await readFile(resolve(root,'index.html'),'utf8');
await writeFile(resolve(output,'index.html'),html.replace('<!-- EXAM -->',await readFile(resolve(root,'exam.html'),'utf8')));
for (const [file, name] of Object.entries({
 'pdfjs-dist/build/pdf.min.js':'pdf.js','pdfjs-dist/build/pdf.worker.min.js':'pdf.worker.js',
 'fflate/umd/index.js':'fflate.js','mathjs/lib/browser/math.js':'math.js'
})) await cp(resolve(root,'node_modules',file),resolve(output,'vendor',name));
const font = resolve(root, 'node_modules/@fontsource-variable/manrope');
for (const subset of ['latin','latin-ext','vietnamese']) {
  await cp(resolve(font,'files/manrope-'+subset+'-wght-normal.woff2'), resolve(output,'vendor/fonts/'+subset+'.woff2'));
}
await cp(resolve(font,'LICENSE'), resolve(output,'vendor/fonts/Manrope-LICENSE.txt'));
console.log(`Copied ${files.length} app files into www/`);
