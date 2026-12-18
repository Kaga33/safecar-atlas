// The native login form must work before any script, stylesheet or session response arrives.
export const teamHtml = `<!doctype html>
<html lang="zh-CN"><head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>车安图鉴 · 团队工作台</title>
<style>
body{margin:0;background:#f4f5f7;color:#111418;font-family:system-ui,"Microsoft YaHei",sans-serif}
#entry{font-size:14px;line-height:1.6}
#entry[hidden],#entry [hidden]{display:none}
#entry header{background:white;border-bottom:1px solid #cbd5e1}
#entry h1{max-width:992px;margin:auto;padding:12px 16px;font-size:16px}
#entry h1 span{padding-left:8px;border-left:4px solid #1d4ed8}
#entry small{padding-left:8px;font-size:14px;font-weight:400;color:#475569}
#entry main{max-width:448px;margin:10vh auto 0;padding:12px}
#entry section{background:white;border:1px solid #cbd5e1;border-radius:4px;padding:24px}
#entry h2{margin:12px 0 8px;font-size:24px;line-height:1.4}
#entry p{margin:0 0 20px;color:#334155}
#entry .brand{font-size:12px;letter-spacing:2px;color:#1d4ed8;font-weight:600}
#entry button{width:100%;min-height:48px;background:#1d4ed8;color:white;font:inherit;font-size:16px;font-weight:600;border:none;border-radius:4px;cursor:pointer}
#entry button:hover{background:#1e40af}
#entry form[hidden]+footer{flex-direction:column-reverse}
#entry form[hidden]+footer #retry{justify-content:center;background:#1d4ed8;color:white;border-radius:4px;font-size:16px;font-weight:600}
#entry a{display:inline-flex;align-items:center;min-height:44px;color:#1d4ed8;text-decoration:none}
#entry a:hover{text-decoration:underline}
#entry footer{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-top:10px}
#entry :focus-visible{outline:3px solid #2563eb;outline-offset:3px}
#entry #entry-status:not(:empty){background:#fffbeb;color:#78350f;padding:10px 12px;margin:0 0 16px}
#entry #entry-status:empty{display:none}
</style>
</head><body>
<div id="entry">
<header><h1><span>车安图鉴</span><small>团队工作台</small></h1></header>
<main><section>
<div class="brand">SAFECAR ATLAS</div>
<h2>登录团队工作台</h2>
<p>仅限站长开通的账号。登录后可提交车型资料、查看团队草稿与跟进审核。采纳的建议不会自动发布。</p>
<div id="entry-status" role="status"></div>
<form action="/auth/login" method="post"><button type="submit">使用团队账号登录</button></form>
<footer><a href="https://www.safecar.dpdns.org/">返回车安图鉴主站</a><a id="retry" href="/">重新加载</a></footer>
<noscript>登录后需要启用 JavaScript 才能使用工作台。</noscript>
</section></main>
</div>
<div id="root"></div>
<script type="module" src="/src/workbench/teamEntry.ts"></script>
</body></html>`;
