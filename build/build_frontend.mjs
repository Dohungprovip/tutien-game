// Đóng gói frontend: static/ (mã nguồn đọc được) -> public/ (server phục vụ khi có).
//
// - Mỗi trang (index, admin, giftcode-admin) chỉ còn một khung HTML rỗng: <head> + một thẻ <script>.
//   Toàn bộ markup của <body> được mã hóa và nhét vào bundle JS, chèn vào trang lúc chạy.
// - JS: terser (nén) rồi javascript-obfuscator (làm rối). Không xuất source map.
// - CSS: gộp style.css + <style> nội tuyến, nén bằng clean-css.
// - Tên file theo mã băm nội dung (public/b/<hash>.js|css) nên cache trình duyệt luôn đúng phiên bản.
// - Ảnh, âm thanh, font được chép nguyên.
//
// Chạy:  cd build && npm install && npm run build
import { createHash } from 'node:crypto';
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import CleanCSS from 'clean-css';
import { minify as minifyHtml } from 'html-minifier-terser';
import JavaScriptObfuscator from 'javascript-obfuscator';
import { minify as terser } from 'terser';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const SRC = join(ROOT, 'static');
const OUT = join(ROOT, 'public');
const PAGES = ['index.html', 'admin.html', 'giftcode-admin.html'];
const BUNDLED = new Set([...PAGES, 'game.js', 'style.css']);   // không chép bản đọc được sang public/

const hash = (s) => createHash('sha256').update(s).digest('hex').slice(0, 12);
const kb = (n) => `${(n / 1024).toFixed(0)} KB`;

function emit(ext, content) {
    const name = `b/${hash(content)}.${ext}`;
    writeFileSync(join(OUT, name), content);
    return `/static/${name}`;
}

async function packJs(code) {
    const min = await terser(code, {
        ecma: 2020,
        compress: { passes: 2, drop_debugger: true },
        mangle: true,             // chỉ đổi tên biến cục bộ; hàm toàn cục giữ tên vì HTML gọi qua onclick="..."
        format: { comments: false },
    });
    return JavaScriptObfuscator.obfuscate(min.code, {
        compact: true,
        target: 'browser',
        renameGlobals: false,
        identifierNamesGenerator: 'hexadecimal',
        stringArray: true,
        stringArrayEncoding: ['base64'],
        stringArrayThreshold: 0.75,
        stringArrayRotate: true,
        stringArrayShuffle: true,
        splitStrings: false,
        controlFlowFlattening: false,  // tắt: làm chậm game rõ rệt với file JS lớn
        deadCodeInjection: false,
        selfDefending: false,
        debugProtection: false,        // không chặn DevTools (theo yêu cầu: không anti-devtool)
        sourceMap: false,
    }).getObfuscatedCode();
}

function packCss(css) {
    const r = new CleanCSS({ level: 1, inline: false, rebase: false }).minify(css);
    if (r.errors.length) throw new Error('CSS: ' + r.errors.join('; '));
    return r.styles;
}

const pick = (re, s) => (s.match(re) || [, ''])[1];

async function buildPage(page, cssUrl) {
    const html = readFileSync(join(SRC, page), 'utf8');
    let head = pick(/<head[^>]*>([\s\S]*?)<\/head>/i, html);
    const bodyAttrs = pick(/<body([^>]*)>/i, html);
    let body = pick(/<body[^>]*>([\s\S]*)<\/body>/i, html);
    const htmlAttrs = pick(/<html([^>]*)>/i, html);

    // Script: gom theo đúng thứ tự xuất hiện, bỏ khỏi markup.
    const scripts = [];
    body = body.replace(/<script([^>]*)>([\s\S]*?)<\/script>/gi, (_, attrs, inline) => {
        const src = pick(/src="([^"?]+)/i, attrs);
        scripts.push(src ? readFileSync(join(SRC, src.replace(/^\/static\//, '')), 'utf8') : inline);
        return '';
    });
    // CSS: <link> tới style.css và <style> nội tuyến -> một file đã nén.
    let css = '';
    head = head.replace(/<style[^>]*>([\s\S]*?)<\/style>/gi, (_, s) => { css += s + '\n'; return ''; });
    head = head.replace(/<link[^>]*href="\/static\/style\.css[^"]*"[^>]*>/gi, () => '<link rel="stylesheet" href="' + cssUrl + '">');
    let pageCss = '';
    if (css.trim()) pageCss = `<link rel="stylesheet" href="${emit('css', packCss(css))}">`;

    const markup = await minifyHtml(body, { collapseWhitespace: true, conservativeCollapse: true, removeComments: true, minifyCSS: true });
    const encoded = Buffer.from(markup, 'utf8').toString('base64');
    const loader = `(function(){var b=atob(${JSON.stringify(encoded)}),u=new Uint8Array(b.length);for(var i=0;i<b.length;i++)u[i]=b.charCodeAt(i);document.body.insertAdjacentHTML('afterbegin',new TextDecoder().decode(u));var s=document.currentScript;if(s)s.remove();})();`;
    const js = await packJs(loader + '\n;\n' + scripts.join('\n;\n'));
    const jsUrl = emit('js', js);

    const shell = await minifyHtml(
        `<!doctype html><html${htmlAttrs}><head>${head}${pageCss}</head><body${bodyAttrs}><script src="${jsUrl}"></script></body></html>`,
        { collapseWhitespace: true, removeComments: true },
    );
    writeFileSync(join(OUT, page), shell);
    console.log(`  ${page}: khung ${kb(shell.length)}, JS ${kb(js.length)} (gốc ${kb(Buffer.byteLength(scripts.join('') + markup))})`);
}

function walk(dir) {
    return readdirSync(dir).flatMap((f) => (statSync(join(dir, f)).isDirectory() ? walk(join(dir, f)) : [join(dir, f)]));
}

// ------------------------------------------------------------------ chạy
rmSync(OUT, { recursive: true, force: true });
mkdirSync(join(OUT, 'b'), { recursive: true });
for (const f of walk(SRC)) {
    const rel = relative(SRC, f);
    if (BUNDLED.has(rel)) continue;
    mkdirSync(dirname(join(OUT, rel)), { recursive: true });
    cpSync(f, join(OUT, rel));
}
const css = packCss(readFileSync(join(SRC, 'style.css'), 'utf8'));
const cssUrl = emit('css', css);
console.log(`style.css: ${kb(statSync(join(SRC, 'style.css')).size)} -> ${kb(css.length)}`);
for (const page of PAGES) {
    if (existsSync(join(SRC, page))) await buildPage(page, cssUrl);
}
console.log('Xong: public/ đã sẵn sàng. Server tự phục vụ public/ khi có public/index.html.');
