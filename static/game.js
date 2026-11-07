let token = localStorage.getItem('tt_token') || '';
let player = null;
const $ = id => document.getElementById(id);

// V94.1 · Ghi nhớ đúng màn hình và bản đồ đang xem sau khi refresh trình duyệt.
const TT_ACTIVE_PAGE_KEY = 'tt_active_page_v941';
const TT_OPEN_MAP_KEY = 'tt_open_map_v941';
function rememberActivePage(name) {
    try { localStorage.setItem(TT_ACTIVE_PAGE_KEY, String(name || 'home')); } catch (e) { }
}
function savedActivePage() {
    try {
        const name = String(localStorage.getItem(TT_ACTIVE_PAGE_KEY) || 'home');
        return document.getElementById('page-' + name) ? name : 'home';
    } catch (e) { return 'home'; }
}
function rememberOpenMap(id) {
    const n = Number(id || 0);
    if (!Number.isFinite(n) || n <= 0) return;
    try { localStorage.setItem(TT_OPEN_MAP_KEY, String(n)); } catch (e) { }
}
function savedOpenMap() {
    try {
        const n = Number(localStorage.getItem(TT_OPEN_MAP_KEY) || 0);
        return Number.isFinite(n) && n > 0 ? n : 0;
    } catch (e) { return 0; }
}

// Icon PNG dùng chung cho nội dung render động bằng JavaScript.
const ICON_SWORD = '<img src="/static/assets/kiem-chien-dau.webp" class="ui-inline-icon" alt="Chiến đấu">';
const ICON_RING = '<img src="/static/assets/menu/nhan-khong-gian.webp" class="ui-inline-icon" alt="Nhẫn Không Gian">';
const ICON_CITY = '<img src="/static/assets/menu/vao-thanh.webp" class="ui-inline-icon" alt="Vào thành">';
const ICON_PET = '<img src="/static/assets/menu/linh-thu.webp" class="ui-inline-icon" alt="Linh Thú">';

// --- Nhạc nền: chạy xuyên suốt từ lúc mở game ---
(function initBgMusic() {
    const audio = $('bgMusic');
    const btn = $('musicToggle');
    if (!audio || !btn) return;
    audio.volume = ttSettings().musicVol;
    let muted = localStorage.getItem('tt_music_muted') === '1';
    const applyIcon = () => {
        btn.textContent = '';
        btn.classList.toggle('muted', muted);
        btn.setAttribute('aria-pressed', muted ? 'false' : 'true');
        btn.title = muted ? 'Bật nhạc nền' : 'Tắt nhạc nền';
    };
    applyIcon();
    audio.muted = muted;

    const tryPlay = () => {
        audio.play().catch(() => {
            // Trình duyệt chặn autoplay có âm thanh: chờ tương tác đầu tiên rồi phát lại.
            const resume = () => {
                audio.play().catch(() => { });
                document.removeEventListener('click', resume);
                document.removeEventListener('keydown', resume);
                document.removeEventListener('touchstart', resume);
            };
            document.addEventListener('click', resume, { once: true });
            document.addEventListener('keydown', resume, { once: true });
            document.addEventListener('touchstart', resume, { once: true });
        });
    };
    // V95: không tải nhạc ngay khi mở web; chờ tương tác đầu tiên.
    if (!muted) {
        const resumeOnce = () => tryPlay();
        document.addEventListener('pointerdown', resumeOnce, { once: true, passive: true });
        document.addEventListener('keydown', resumeOnce, { once: true });
    }

    window.toggleMusic = () => {
        muted = !muted;
        audio.muted = muted;
        localStorage.setItem('tt_music_muted', muted ? '1' : '0');
        applyIcon();
        if (!muted) tryPlay();
    };
})();

// V108: hạn chế gửi request thừa.
// - GET giống hệt đang chờ trả lời thì dùng chung một request (nhiều chỗ cùng tải một dữ liệu).
// - Thao tác ghi giống hệt (cùng đường dẫn + nội dung) đang chờ thì không gửi lần hai (bấm đúp).
// - Server báo 429 thì tạm ngưng các GET trong thời gian Retry-After thay vì gửi dồn tiếp.
const __apiInflight = new Map();
let __apiBackoffUntil = 0, __apiBackoffToast = 0;
function api(path, opt = {}) {
    opt.headers = {
        ...(opt.headers || {}),
        'Content-Type': 'application/json',
        ...(token ? {
            'Authorization': 'Bearer ' + token
        } : {})
    };
    const method = String(opt.method || 'GET').toUpperCase();
    const key = method + ' ' + path + (method === 'GET' ? '' : ' ' + (typeof opt.body === 'string' ? opt.body : ''));
    if (__apiInflight.has(key)) return __apiInflight.get(key);
    if (method === 'GET' && Date.now() < __apiBackoffUntil) {
        return Promise.reject(new Error(`Đang tạm chậm lại, thử lại sau ${Math.ceil((__apiBackoffUntil - Date.now()) / 1000)} giây.`));
    }
    const req = fetch(path, opt).then(async r => {
        let j = await r.json().catch(() => ({}));
        if (r.status === 429) {
            const wait = Math.max(1, Number(r.headers.get('Retry-After') || 2));
            __apiBackoffUntil = Math.max(__apiBackoffUntil, Date.now() + wait * 1000);
            if (Date.now() - __apiBackoffToast > 4000) { __apiBackoffToast = Date.now(); setTimeout(() => toast(j.detail || 'Thao tác quá nhanh, hãy chậm lại một chút.', true), 0); }
        }
        if (!r.ok) {
            const d = j.detail;
            throw new Error(Array.isArray(d) ? 'Thông tin gửi lên chưa hợp lệ.' : (d || 'Có lỗi xảy ra'));
        }
        const pendingKyNgo = j?.ky_ngo || j?.result?.ky_ngo || null;
        if (pendingKyNgo) setTimeout(() => handleKyNgoPayload(pendingKyNgo), 0);
        return j
    }).finally(() => { __apiInflight.delete(key); });
    __apiInflight.set(key, req);
    return req;
}

// V99 · Thông báo xếp chồng: tối đa 3, thời gian theo độ dài, gộp tin trùng, chạm để tắt.
const TT_TOAST_MAX = 3;
function toast(msg, bad = false, opts = null) {
    const text = String(msg ?? '').trim();
    if (!text) return;
    const combat = !!(opts && opts.combat);
    if (combat && !ttSettings().dmgPopup) return;
    let stack = $('ttToastStack');
    if (!stack) {
        stack = document.createElement('div');
        stack.id = 'ttToastStack';
        stack.className = 'tt-toast-stack';
        stack.setAttribute('aria-live', 'polite');
        document.body.appendChild(stack);
    }
    const ms = Math.min(9000, Math.max(2600, 1800 + text.length * 55)) + (bad ? 1500 : 0);
    const same = [...stack.children].find(t => t.dataset.msg === text && t.classList.contains('bad') === !!bad && !t.classList.contains('leaving'));
    if (same) {
        const n = Number(same.dataset.count || 1) + 1;
        same.dataset.count = n;
        const c = same.querySelector('.tt-toast-count');
        if (c) { c.textContent = '×' + n; c.hidden = false; }
        same.__ttArm(ms);
        return;
    }
    const el = document.createElement('div');
    el.className = 'tt-toast' + (bad ? ' bad' : '') + (combat ? ' combat' : '');
    el.dataset.msg = text;
    el.dataset.count = 1;
    el.setAttribute('role', bad ? 'alert' : 'status');
    el.tabIndex = 0;
    el.title = 'Chạm để tắt';
    const body = document.createElement('span');
    body.className = 'tt-toast-text';
    body.textContent = text;
    const count = document.createElement('b');
    count.className = 'tt-toast-count';
    count.hidden = true;
    const bar = document.createElement('i');
    bar.className = 'tt-toast-timer';
    el.append(body, count, bar);
    let timer = 0, left = ms, started = 0;
    const leave = () => {
        if (el.classList.contains('leaving')) return;
        clearTimeout(timer);
        el.classList.add('leaving');
        setTimeout(() => { el.remove(); ttSyncCombatMute(); }, 220);
    };
    const run = () => { started = Date.now(); clearTimeout(timer); timer = setTimeout(leave, left); el.classList.remove('paused'); };
    const pause = () => { if (!started) return; clearTimeout(timer); left = Math.max(800, left - (Date.now() - started)); started = 0; el.classList.add('paused'); };
    el.__ttArm = (t) => { left = t; el.style.setProperty('--tt-left', t + 'ms'); bar.style.animation = 'none'; void bar.offsetWidth; bar.style.animation = ''; run(); };
    el.style.setProperty('--tt-left', ms + 'ms');
    el.addEventListener('click', leave);
    el.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === 'Escape' || e.key === ' ') { e.preventDefault(); leave(); } });
    el.addEventListener('pointerenter', pause);
    el.addEventListener('pointerleave', run);
    el.addEventListener('focus', pause);
    el.addEventListener('blur', run);
    stack.appendChild(el);
    const live = [...stack.children].filter(t => t.classList.contains('tt-toast') && !t.classList.contains('leaving'));
    while (live.length > TT_TOAST_MAX) { const old = live.shift(); old.click(); }
    ttSyncCombatMute(stack);
    run();
}

// Nút "Tắt popup sát thương": chỉ hiện khi đang có popup sát thương, luôn nằm cuối chồng thông báo.
function ttSyncCombatMute(stack) {
    stack = stack || $('ttToastStack');
    if (!stack) return;
    let btn = $('ttCombatMute');
    if (!stack.querySelector('.tt-toast.combat:not(.leaving)')) { btn?.remove(); return; }
    if (!btn) {
        btn = document.createElement('button');
        btn.id = 'ttCombatMute';
        btn.type = 'button';
        btn.className = 'tt-toast-mute';
        btn.textContent = '🔕 Tắt popup sát thương';
        btn.addEventListener('click', (e) => { e.stopPropagation(); ttSetCombatToasts(false); });
    }
    if (stack.lastElementChild !== btn) stack.appendChild(btn);
}
function ttSetCombatToasts(on) {
    ttSaveSettings({ dmgPopup: !!on });
    ttSyncSettingsUi();
    if (on) return;
    $('ttToastStack')?.querySelectorAll('.tt-toast.combat').forEach(t => t.remove());
    $('ttCombatMute')?.remove();
    toast('Đã tắt popup sát thương. Bật lại trong ⚙️ Âm thanh & chiến đấu.');
}

// ===== V96 · Realtime WebSocket (có polling fallback) =====
let __rtSocket = null;
let __rtReady = false;
let __rtRetryTimer = null;
let __rtRetryDelay = 1000;
function realtimeConnected() {
    return !!(__rtReady && __rtSocket && __rtSocket.readyState === WebSocket.OPEN);
}
function closeRealtime() {
    __rtReady = false;
    clearTimeout(__rtRetryTimer); __rtRetryTimer = null;
    if (__rtSocket) { try { __rtSocket.close(); } catch (e) {} }
    __rtSocket = null;
}
function scheduleRealtimeReconnect() {
    if (!token || __rtRetryTimer) return;
    const delay = __rtRetryDelay;
    __rtRetryDelay = Math.min(30000, Math.round(__rtRetryDelay * 1.7));
    __rtRetryTimer = setTimeout(() => { __rtRetryTimer = null; connectRealtime(); }, delay);
}
function handleRealtimeEvent(msg) {
    const type = String(msg?.type || '');
    if (type === 'ready') { __rtReady = true; __rtRetryDelay = 1000; return; }
    if (type === 'world_chat_new') {
        if ($('page-worldchat')?.classList.contains('active')) loadWorldChat(false);
        return;
    }
    if (type === 'private_chat_new') {
        setTimeout(() => {
            const uid = Number(msg.from_user_id || 0);
            const activelyReading = !$('privateChatDock')?.classList.contains('hidden') && Number(__privateChatTarget) === uid;
            if (activelyReading) loadPrivateMessages(false);
            else {
                const text = String(msg?.row?.noi_dung || '').trim();
                toast(`💬 Tin nhắn riêng từ ${msg.from_name || 'Đạo Hữu'}${text ? ': ' + (text.length > 80 ? text.slice(0,80) + '…' : text) : ''}`);
            }
            loadPrivateChatContacts();
        }, 0);
        return;
    }
    if (type === 'raid_update') { setTimeout(() => pollRaidNotifications(true), 0); return; }
    if (type === 'trade_update') {
        toast('🤝 Có cập nhật giao dịch mới.');
        if (!$('tradeCenter')?.classList.contains('hidden')) loadTradeSessions();
        return;
    }
    if (type === 'social_update') {
        if ($('page-social')?.classList.contains('active')) loadSocial(window.__socialType || 0);
    }
}
function connectRealtime() {
    if (!token || typeof WebSocket === 'undefined') return;
    if (__rtSocket && (__rtSocket.readyState === WebSocket.OPEN || __rtSocket.readyState === WebSocket.CONNECTING)) return;
    clearTimeout(__rtRetryTimer); __rtRetryTimer = null;
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = new WebSocket(`${proto}//${location.host}/ws/realtime`);
    __rtSocket = ws; __rtReady = false;
    ws.addEventListener('open', () => {
        try { ws.send(JSON.stringify({type:'auth', token})); } catch (e) {}
    });
    ws.addEventListener('message', ev => {
        try { handleRealtimeEvent(JSON.parse(ev.data)); } catch (e) {}
    });
    ws.addEventListener('close', ev => {
        if (__rtSocket === ws) { __rtSocket = null; __rtReady = false; }
        if (Number(ev.code) !== 4401) scheduleRealtimeReconnect();
    });
    ws.addEventListener('error', () => { try { ws.close(); } catch (e) {} });
}

// ===== V89 · Màn hình kết quả lớn =====
function fmtResultNum(v){return Number(v||0).toLocaleString('vi-VN')}
function resultRow(label,value,cls=''){return `<div class="game-result-row ${cls}"><span>${label}</span><b>${value}</b></div>`}
function resultItems(items,sign='+'){const rows=(items||[]).filter(x=>Number(x?.so_luong||0)>0);if(!rows.length)return '<div class="game-result-empty">Không có vật phẩm rơi thêm.</div>';return `<div class="game-result-items">${rows.map((x,i)=>`<div class="game-result-item"><span class="game-result-index">${i+1}</span><div><b>${socialEsc(x.ten||'Vật phẩm')}</b><small>Số lượng</small></div><strong>${sign}${fmtResultNum(x.so_luong)}</strong></div>`).join('')}</div>`}
function showGameResultModal({title='Kết quả',subtitle='',icon='🏆',html='',bad=false}={}){const modal=$('gameResultModal');if(!modal)return toast(title+(subtitle?': '+subtitle:''),bad);$('gameResultTitle').textContent=title;$('gameResultSubtitle').textContent=subtitle||'';$('gameResultIcon').textContent=icon;$('gameResultBody').innerHTML=html||'';modal.classList.toggle('game-result-bad',!!bad);modal.classList.remove('hidden');document.body.classList.add('result-modal-open')}
function closeGameResultModal(){$('gameResultModal')?.classList.add('hidden');document.body.classList.remove('result-modal-open')}
function showPveResult(result){if(!result?.ended)return;if(result.win){showGameResultModal({title:'Chiến thắng',subtitle:'Chiến lợi phẩm từ yêu thú',icon:'🏆',html:resultRow('Tu Vi nhận được',`+${fmtResultNum(result.exp)} Tu Vi`,'gain')+`<h3 class="game-result-section-title">🎁 Vật phẩm nhận được</h3>`+resultItems(result.rewards||[])});return}const death=result.death||{},lost=death.mat_tien||[];showGameResultModal({title:'Chiến đấu thất bại',subtitle:death.thanh_ten?`Đã trở về ${death.thanh_ten}`:'Bạn đã bị đánh bại',icon:'💥',bad:true,html:resultRow('HP sau khi hồi',`${fmtResultNum(death.hp)} HP`)+`<h3 class="game-result-section-title">Tài nguyên tổn thất</h3>`+(lost.length?resultItems(lost,'-'):'<div class="game-result-empty">Không mất tiền tệ.</div>')})}
function showRaidResult(r){const win=r?.ket_qua==='thang',money=r?.tien_chuyen||[];showGameResultModal({title:win?'Đột kích thành công':'Đột kích thất bại',subtitle:win?'Chiến lợi phẩm Động Phủ':'Kết quả Đột Kích Động Phủ',icon:win?'⚔️':'🛡️',bad:!win,html:resultRow(win?'Tu Vi cướp được':'Tu Vi bị mất',`${win?'+':'-'}${fmtResultNum(r?.exp_chuyen)} Tu Vi`,win?'gain':'loss')+(win?`<h3 class="game-result-section-title">💰 Tiền tệ nhận được</h3>${resultItems(money)}`:`<div class="game-result-note">${socialEsc(r?.message||'')}</div>`)})}
function showRetreatAutoResult(r){if(!r?.auto||!r?.reached_exp_cap)return;const mins=Math.max(0,Number(r.duration_minutes||0)),hours=Math.floor(mins/60),remain=mins%60,timeText=hours>0?`${hours} giờ${remain?` ${remain} phút`:''}`:`${mins} phút`;showGameResultModal({title:'Bế Quan tự kết thúc',subtitle:'Tu Vi tầng hiện tại đã đạt ngưỡng',icon:'🌙',html:resultRow('Thời gian để đạt ngưỡng',timeText)+resultRow('Tu Vi nhận được',`+${fmtResultNum(r.exp_gain)} Tu Vi`,'gain')+resultRow('Tu Vi hiện tại',`${fmtResultNum(r.final_exp)} / ${fmtResultNum(r.required_exp)}`)+(Number(r.dong_phu_bonus_exp||0)>0?resultRow('Bonus Dạ Linh Châu',`+${fmtResultNum(r.dong_phu_bonus_exp)} Tu Vi`,'gain'):'')+`<div class="game-result-note">Bạn có thể Thăng Tầng hoặc Đột Phá để tiếp tục tu luyện.</div>`})}
function showPvpResult(b,won){const r=b?.reward||{};let html='';if(won){if(Number(r.co_duyen||0)>0)html+=resultRow('Cơ Duyên nhận được',`+${fmtResultNum(r.co_duyen)}`,'gain');else{html+=resultRow('Tu Vi nhận được',`+${fmtResultNum(r.exp_tu_vi)} Tu Vi`,'gain');html+=`<h3 class="game-result-section-title">💰 Tiền tệ nhận được</h3>${resultItems(r.tien||[])}`}}else html='<div class="game-result-note">Bạn đã thất bại trong trận Đối Chiến.</div>';showGameResultModal({title:won?'Đối Chiến chiến thắng':'Đối Chiến thất bại',subtitle:won?'Phần thưởng trận đấu':'Kết quả trận đấu',icon:won?'🏆':'💀',bad:!won,html})}
function showDungeonResult(r){const res=r?.result;if(!res)return;const msg=String(res.message||''),drops=res.drops||[],noteworthy=!!res.ended||!!res.completed||!!res.waiting_buff||/Vượt tầng|Phá đảo/i.test(msg);if(!noteworthy)return;showGameResultModal({title:res.completed?'Phá đảo Bí Cảnh':(res.failed?'Bí Cảnh thất bại':'Kết quả Bí Cảnh'),subtitle:msg,icon:res.completed?'🏆':(res.failed?'💀':'🌀'),bad:!!res.failed,html:drops.length?`<h3 class="game-result-section-title">🎁 Vật phẩm nhận được</h3>${resultItems(drops)}`:'<div class="game-result-empty">Không có vật phẩm rơi thêm ở lượt này.</div>'})}
function esc(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}

function showResourceResult(r){
    const x=r?.reward||{};if(!x?.ten)return;
    const prof=x.profession||{};
    showGameResultModal({title:x.loai==='thao_duoc'?'Thu thập Thảo Dược hoàn tất':'Khai thác Khoáng Vật hoàn tất',subtitle:x.slot==='pet'?'Linh Thú đã hoàn thành chuyến Sản Vật':'Chuyến Sản Vật đã hoàn thành',icon:x.loai==='thao_duoc'?'🌿':'⛏️',html:resultRow('EXP nghề Sản Vật',`+${fmtResultNum(x.exp_gain)} EXP`,'gain')+`<h3 class="game-result-section-title">🎁 Sản vật nhận được</h3>`+resultItems([{ten:x.ten,so_luong:x.qty}])+resultRow('Độ tinh khiết',`${socialEsc(x.do_tinh_khiet_ten||'')} ${fmtResultNum(x.do_tinh_khiet)}%`)})
}
function showAlchemyResult(r){
    const ok=r?.ket_qua==='THANH_CONG',explode=r?.ket_qua==='NO_LO',pr=r?.profession||{},secs=Number(r?.duration_seconds||0);
    let html=resultRow('Kết quả',ok?'Thành Đan':(explode?'Nổ Lò':'Thất bại'),ok?'gain':'loss')+resultRow('Thời gian nghề',`${Math.max(1,Math.ceil(secs/60))} phút`)+resultRow('EXP nghề Đan Đạo',`+${fmtResultNum(pr.exp_nhan)} EXP`,'gain');
    if(ok){html+=`<h3 class="game-result-section-title">💊 Thành phẩm</h3>`+resultItems([{ten:r.cong_thuc_nhan_dien||'Đan dược',so_luong:r.so_luong_nhan||1}])+resultRow('Phẩm chất',socialEsc(r.pham_chat_dan||'Không rõ'))}
    else html+=`<div class="game-result-note">${socialEsc(r.message||'')}</div>`;
    showGameResultModal({title:ok?'Luyện Đan thành công':(explode?'Nổ Lò':'Luyện Đan thất bại'),subtitle:ok?'Đan dược đã được đưa vào Giới Chỉ':'Nguyên liệu đã được xử lý',icon:ok?'🔥':(explode?'💥':'🌫️'),bad:!ok,html})
}
function showForgingResult(r){
    const ok=r?.ket_qua==='THANH_CONG',pr=r?.profession||{},secs=Number(r?.duration_seconds||0);
    let html=resultRow('Kết quả',ok?'Thành công':'Thất bại',ok?'gain':'loss')+resultRow('Thời gian nghề',`${Math.max(1,Math.ceil(secs/60))} phút`)+resultRow('EXP nghề Khí Đạo',`+${fmtResultNum(pr.exp_nhan)} EXP`,'gain');
    if(ok){html+=`<h3 class="game-result-section-title">🔨 Thành phẩm</h3>`+resultItems([{ten:r.thanh_pham||'Pháp bảo',so_luong:r.so_luong||1}])+resultRow('Độ tinh khiết',`${socialEsc(r.do_tinh_khiet||'')} ${fmtResultNum(r.do_tinh_khiet_percent)}%`)+resultRow('Tỷ lệ thành công',`${Number(r.ti_le||0).toFixed(2)}%`)}
    else html+=resultRow('Tỷ lệ thành công',`${Number(r.ti_le||0).toFixed(2)}%`)+`<div class="game-result-note">${socialEsc(r.message||'')}</div>`;
    showGameResultModal({title:ok?'Luyện Khí thành công':'Luyện Khí thất bại',subtitle:ok?'Thành phẩm đã được đưa vào Giới Chỉ':'Nguyên liệu đã tiêu hao',icon:ok?'🔨':'💨',bad:!ok,html})
}
const TT_SAVED_ACCOUNTS_KEY = 'tt_saved_accounts_v39';
function getSavedAccounts() {
    try {
        const rows = JSON.parse(localStorage.getItem(TT_SAVED_ACCOUNTS_KEY) || '[]');
        return Array.isArray(rows) ? rows.filter(x => x && x.username && x.password).slice(0, 5) : [];
    } catch { return []; }
}
function putSavedAccount(username, password) {
    const rows = getSavedAccounts().filter(x => x.username.toLowerCase() !== username.toLowerCase());
    rows.unshift({ username, password });
    localStorage.setItem(TT_SAVED_ACCOUNTS_KEY, JSON.stringify(rows.slice(0, 5)));
    renderSavedAccounts();
}
function removeSavedAccount(index) {
    const rows = getSavedAccounts(); rows.splice(Number(index), 1);
    localStorage.setItem(TT_SAVED_ACCOUNTS_KEY, JSON.stringify(rows)); renderSavedAccounts();
}
const TT_X_ICON = '<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" fill="none"/></svg>';
function renderSavedAccounts() {
    const dock = $('savedAccountDock'), list = $('savedAccountsList'), panel = $('accountAuthPanel');
    if (!dock || !list) return;
    const rows = getSavedAccounts();
    const onLogin = !panel?.classList.contains('hidden') && !$('authLoginView')?.classList.contains('hidden');
    const show = !!rows.length && onLogin;
    dock.classList.toggle('hidden', !show);
    panel?.classList.toggle('is-split', show);
    const current = String($('username')?.value || '').trim().toLowerCase();
    list.innerHTML = rows.map((x, i) => {
        const name = String(x.username), on = name.toLowerCase() === current;
        return `<div class="saved-account-row${on ? ' is-current' : ''}">
            <button type="button" class="saved-login" onclick="loginSavedAccount(${i})" aria-pressed="${on}">
                <span class="saved-mono" aria-hidden="true">${esc(name.charAt(0).toUpperCase())}</span>
                <span class="saved-name">${esc(name)}</span>
            </button>
            <button type="button" class="saved-remove" onclick="removeSavedAccount(${i})" title="Xóa khỏi danh sách đã lưu" aria-label="Xóa ${esc(name)} khỏi danh sách đã lưu">${TT_X_ICON}</button>
        </div>`;
    }).join('');
}
function loginSavedAccount(index) {
    const a = getSavedAccounts()[Number(index)]; if (!a) return;
    $('username').value = a.username;
    $('password').value = a.password;
    if ($('rememberAccount')) $('rememberAccount').checked = true;
    authShowMode('login');
    renderSavedAccounts();
    $('authMsg').textContent = `Đã điền ${a.username}. Bấm Đăng nhập để vào game.`;
    setTimeout(() => document.querySelector('#authLoginView .auth-submit')?.focus(), 40);
}

// V108: màn đăng nhập và tạo tài khoản tách thành hai thẻ riêng.
function authShowMode(mode) {
    const reg = mode === 'register';
    $('authLoginView')?.classList.toggle('hidden', reg);
    $('authRegisterView')?.classList.toggle('hidden', !reg);
    for (const [id, on] of [['authTabLogin', !reg], ['authTabRegister', reg]]) {
        const t = $(id); if (!t) continue;
        t.classList.toggle('active', on); t.setAttribute('aria-selected', String(on));
    }
    $('authMsg').textContent = '';
    renderSavedAccounts();
    setTimeout(() => $(reg ? 'regUsername' : ($('username')?.value ? 'password' : 'username'))?.focus(), 30);
}
// Ô tên tài khoản đổi thì đánh dấu lại tài khoản đã lưu tương ứng.
$('username')?.addEventListener('input', () => renderSavedAccounts());
window.authShowMode = authShowMode;
let __authBusy = false;
async function auth(mode) {
    const reg = mode === 'register';
    const username = $(reg ? 'regUsername' : 'username').value.trim(), password = $(reg ? 'regPassword' : 'password').value;
    const msg = $('authMsg');
    if (!username || !password) { msg.textContent = 'Hãy nhập tài khoản và mật khẩu.'; return; }
    if (reg) {
        // Cùng luật với server (AuthBody) để báo lỗi dễ hiểu trước khi gửi.
        if (!/^[A-Za-z0-9_-]{3,20}$/.test(username)) { msg.textContent = 'Tên tài khoản cần 3–20 ký tự, chỉ gồm chữ không dấu, số, _ hoặc -.'; return; }
        if (password.length < 4) { msg.textContent = 'Mật khẩu cần ít nhất 4 ký tự.'; return; }
        if (password !== $('regPassword2').value) { msg.textContent = 'Hai lần nhập mật khẩu không khớp.'; return; }
    }
    if (__authBusy) return;
    __authBusy = true;
    document.querySelectorAll('.auth-submit').forEach(b => { b.disabled = true; });
    msg.textContent = reg ? 'Đang tạo tài khoản...' : 'Đang đăng nhập...';
    try {
        const r = await api('/api/' + mode, { method: 'POST', body: JSON.stringify({ username, password }) });
        token = r.token;
        localStorage.setItem('tt_token', token);
        localStorage.setItem('tt_current_account', username.toLowerCase());
        if ($(reg ? 'regRemember' : 'rememberAccount')?.checked) putSavedAccount(username, password);
        msg.textContent = '';
        if (r.needs_character_name || !r.player) {
            showCharacterSetup();
            return;
        }
        player = r.player;
        if (r.retreat_result) player.retreat_result = r.retreat_result;
        showGame();
    } catch (e) {
        msg.textContent = /object Object/.test(e.message || '') ? 'Thông tin chưa hợp lệ, hãy kiểm tra lại.' : e.message;
    } finally {
        __authBusy = false;
        document.querySelectorAll('.auth-submit').forEach(b => { b.disabled = false; });
    }
}

async function boot() {
    if (!token) return;
    try {
        const r = await api('/api/me');
        if (r && r.needs_character_name) {
            showCharacterSetup();
            return;
        }
        player = r;
        showGame();
    } catch {
        localStorage.removeItem('tt_token');
        token = '';
    }
}

function toggleTitleEquipList() {
    const list = document.getElementById('titleEquipList');
    const btn = document.getElementById('toggleTitleListBtn');

    if (!list || !btn) return;

    const isHidden = list.classList.contains('hidden');

    if (isHidden) {
        list.classList.remove('hidden');
        btn.textContent = 'Ẩn danh hiệu';
    } else {
        list.classList.add('hidden');
        btn.textContent = 'Xem danh hiệu';
    }
}

function logout() {
    closeRealtime();
    localStorage.removeItem('tt_token');
    location.reload()
}

function showCharacterSetup() {
    $('auth').classList.remove('hidden');
    $('game').classList.add('hidden');
    $('accountAuthPanel')?.classList.add('hidden');
    $('characterSetupPanel')?.classList.remove('hidden');
    renderSavedAccounts();
    setTimeout(() => $('daoHieu')?.focus(), 50);
}

async function createCharacter() {
    const ten = $('daoHieu')?.value.trim() || '';
    const gioi_tinh = Number($('characterGender')?.value || 0);
    if (!ten) { $('characterMsg').textContent = 'Hãy nhập Đạo hiệu.'; return; }
    try {
        const r = await api('/api/character/create', { method: 'POST', body: JSON.stringify({ ten, gioi_tinh }) });
        player = r.player;
        $('characterMsg').textContent = r.message || 'Tạo Đạo hiệu thành công.';
        showGame();
    } catch (e) {
        $('characterMsg').textContent = e.message;
    }
}

function showGame() {
    $('auth').classList.add('hidden');
    $('accountAuthPanel')?.classList.remove('hidden');
    $('characterSetupPanel')?.classList.add('hidden');
    $('game').classList.remove('hidden');
    renderPlayer();
    connectRealtime();

    // V95: dữ liệu nặng chỉ tải khi người chơi mở đúng tab.
    // V94.1: refresh trình duyệt phải trở lại đúng tab đang đứng thay vì luôn về Nhân Vật.
    // Chạy ở tick kế tiếp để toàn bộ hàm override của game đã được khởi tạo xong.
    setTimeout(() => {
        const page = savedActivePage();
        if (document.getElementById('page-' + page)) openPage(page);
    }, 0);

    if (player?.retreat_result) { const rr=player.retreat_result; delete player.retreat_result; setTimeout(()=>showRetreatAutoResult(rr),300); }
    // Tài khoản/nhân vật mới luôn được kiểm tra tutorial riêng.
    setTimeout(() => {
        if (shouldStartNewbieTutorial()) startNewbieTutorial();
    }, 900);
    setTimeout(() => loadKyNgoStatus(true).catch(() => {}), 1300);
}


async function refresh() {
    const r = await api('/api/me');
    if (r && r.needs_character_name) { showCharacterSetup(); return; }
    const retreatResult = r?.retreat_result || null;
    player = r;
    renderPlayer();
    loadKyNgoStatus(true).catch(() => {});
    if (retreatResult?.auto && retreatResult?.reached_exp_cap) showRetreatAutoResult(retreatResult);
    else if (retreatResult?.message) toast('🌙 ' + retreatResult.message);
}
async function doCultivate() {
    try {
        let r = await api('/api/cultivate', {
            method: 'POST'
        });
        player = r.player;
        syncCultivateLocalDeadline(true);
        renderPlayer();
        renderCultivateCountdown();
        toast((r.title ? r.title + ': ' : '') + r.message, !r.ok)
    } catch (e) {
        toast(e.message, true)
    }
}
async function doBreakthrough() {
    try {
        let r = await api('/api/breakthrough', {
            method: 'POST'
        });
        player = r.player;
        renderPlayer();
        if (r.dao_tam_status) renderDaoTamStatus(r.dao_tam_status);
        if (r.needs_tam_ma || r.needs_thien_kiep) { openDaoTamCenter(false); toast((r.title ? r.title + ': ' : '') + r.message, false); return; }
        toast((r.title ? r.title + ': ' : '') + r.message, !r.ok)
    } catch (e) {
        toast(e.message, true)
    }
}

function itemIcon(slot) {
    return {
        'Vũ Khí': ICON_SWORD,
        'Đầu Khôi': '👑',
        'Giáp': '🥋',
        'Hộ Uyển': '🛡️',
        'Hài': '🥾',
        'Pháp Bảo': '🔮',
        'Thảo dược dùng cho luyện đan': '🌿',
        'Đan dược thành phẩm': '💊',
        'Lò luyện đan': '🔥',
        'Trận pháp/vật phẩm trận pháp': '🧿'
    }[slot] || '💠'
}
let __inventoryCategory = 'trang_bi';

const INVENTORY_CATEGORIES = [
    { key: 'dan', label: '💊 Đan', types: [10, 14] },
    { key: 'trang_bi', label: '⚔️ Trang bị', types: [1, 2, 3, 4, 5, 6] },
    { key: 'duoc_lieu', label: '🌿 Dược liệu', types: [9] },
    { key: 'khoang_vat', label: '⛏️ Khoáng vật', types: [13] },
    { key: 'tien', label: '💰 Tiền', types: [8] },
    { key: 'khac', label: '📦 Khác', types: [] }
];

function inventoryCategoryOf(item) {
    const type = Number(item?.type ?? item?.type_id ?? item?.type_vp_id ?? 0);
    const slot = String(item?.slot || '').toLowerCase();
    const ten = String(item?.ten || '').toLowerCase();
    const moTa = String(item?.mo_ta || '').toLowerCase();

    const found = INVENTORY_CATEGORIES.find(x => x.types.includes(type));
    if (found) return found.key;

    // Fallback theo dữ liệu mô tả/slot để các DB cũ vẫn được chia tab đúng.
    if (/đan dược|dan duoc|đan phương|dan phuong|linh đan|linh dan/.test(slot + ' ' + ten + ' ' + moTa)) return 'dan';
    if (/thảo dược|thao duoc|dược liệu|duoc lieu|linh thảo|linh thao/.test(slot + ' ' + ten + ' ' + moTa)) return 'duoc_lieu';
    if (/khoáng|khoang|quặng|quang|kim loại|kim loai/.test(slot + ' ' + ten + ' ' + moTa)) return 'khoang_vat';
    if (/tiền|tien|linh thạch|linh thach|nguyên thạch|nguyen thach/.test(slot + ' ' + ten + ' ' + moTa)) return 'tien';
    if (/vũ khí|vu khi|giáp|giap|hộ uyển|ho uyen|hài|hai|pháp bảo|phap bao|trang bị|trang bi/.test(slot + ' ' + moTa)) return 'trang_bi';
    return 'khac';
}

function renderInventoryTabs() {
    const tabs = $('inventoryTabs');
    if (!tabs) return;
    const items = window.__inventoryItems || [];
    tabs.innerHTML = INVENTORY_CATEGORIES.map(cat => {
        const count = items.filter(i => inventoryCategoryOf(i) === cat.key).length;
        const active = __inventoryCategory === cat.key;
        return `<button type="button" class="inventory-tab ${active ? 'active' : ''}" role="tab" aria-selected="${active ? 'true' : 'false'}" onclick="setInventoryCategory('${cat.key}')">${cat.label}<span>${count}</span></button>`;
    }).join('');
}

function inventoryItemUsable(it) {
    return ['dan_phuong', 'sach_ky_nang', 'trung_linh_thu'].includes(String(it.loai)) || /^đan phương/i.test(String(it.slot || '')) || !!it.is_pill || it.key === 'hoi_mau_dan';
}

function renderInventoryGrid() {
    const grid = $('inventoryGrid');
    if (!grid) return;
    const allItems = window.__inventoryItems || [];
    const items = allItems.filter(i => inventoryCategoryOf(i) === __inventoryCategory);
    const category = INVENTORY_CATEGORIES.find(x => x.key === __inventoryCategory);
    grid.innerHTML = items.length ? items.map(i => `
        <div class="item inventory-clickable inventory-compact-card" onclick="openInventoryDetail('${String(i.id).replace(/'/g,"\\'")}')" title="Bấm để xem chi tiết">
            <div class="icon">${itemIcon(i.slot)}</div>
            <h4>${socialEsc(i.ten)}${i.enhance ? ' +' + Number(i.enhance) : ''}</h4>
            <span style="color:${i.do_tinh_khiet_mau || '#f4f4f4'}">${socialEsc(i.pham_cap_ten || 'Chưa rõ phẩm cấp')}</span>
            <footer><span>${i.equipped ? '✅ Đang mặc' : 'x' + Number(i.qty || 1).toLocaleString('vi-VN')}</span>${inventoryItemUsable(i) ? `<button class="gold small" onclick="event.stopPropagation();useInventoryItem('${String(i.vp_key ?? i.id).replace(/'/g,"\\'")}')">${i.loai === 'dan_phuong' ? 'Học' : 'Sử dụng'}</button>` : '<span class="muted">Bấm để xem</span>'}</footer>
        </div>`).join('') : ttEmpty(`Chưa có vật phẩm trong mục ${category?.label || 'này'}.`, 'Vật phẩm rơi ra khi Lịch Luyện, đi Bí Cảnh hoặc mua trong thành.', 'Đi Lịch Luyện', "openPage('fight')");
}

function setInventoryCategory(key) {
    if (!INVENTORY_CATEGORIES.some(x => x.key === key)) return;
    __inventoryCategory = key;
    try { localStorage.setItem('tt_inventory_category', key); } catch (e) {}
    renderInventoryTabs();
    renderInventoryGrid();
}

async function loadInventory() {
    if (!token) return;
    try {
        const r = await api('/api/inventory');
        window.__inventoryItems = r.items || [];
        try {
            const saved = localStorage.getItem('tt_inventory_category');
            if (saved && INVENTORY_CATEGORIES.some(x => x.key === saved)) __inventoryCategory = saved;
        } catch (e) {}
        renderInventoryTabs();
        renderInventoryGrid();
    } catch (e) {
        if ($('inventoryTabs')) $('inventoryTabs').innerHTML = '';
        if ($('inventoryGrid')) $('inventoryGrid').innerHTML = `<p class="muted">${socialEsc(e.message || 'Không tải được Nhẫn Không Gian.')}</p>`;
    }
}

let __selectedInventoryItem = null;
function openInventoryDetail(vpKey) {
    const it = (window.__inventoryItems || []).find(x =>
        String(x.id ?? x.vp_key ?? x.id_vp) === String(vpKey)
    );
    if (!it) {
        console.warn('Không tìm thấy vật phẩm:', vpKey, window.__inventoryItems || []);
        return toast('Không tìm thấy dữ liệu vật phẩm.', true);
    }
    __selectedInventoryItem=it;
    if ($('inventoryDetailTitle')) $('inventoryDetailTitle').textContent=it.ten + (it.enhance ? ' +' + Number(it.enhance) : '');
    const stat=[];
    if (Number(it.atk||0)) stat.push(`Chiến lực +${Math.floor(Number(it.atk)).toLocaleString('vi-VN')}`);
    if (Number(it.atk_percent||0)) stat.push(`Chiến lực +${Math.floor(Number(it.atk_percent))}%`);
    if (Number(it.def||0)) stat.push(`Phòng ngự +${Math.floor(Number(it.def)).toLocaleString('vi-VN')}`);
    if (Number(it.def_percent||0)) stat.push(`Phòng ngự +${Math.floor(Number(it.def_percent))}%`);
    if (Number(it.hp||0)) stat.push(`Khí huyết +${Math.floor(Number(it.hp)).toLocaleString('vi-VN')}`);
    if (Number(it.hp_percent||0)) stat.push(`Khí huyết +${Math.floor(Number(it.hp_percent))}%`);
    if (Number(it.speed||0)) stat.push(`Thân pháp +${Math.floor(Number(it.speed)).toLocaleString('vi-VN')}`);
    if (Number(it.may_man||0)) stat.push(`Khí vận +${Math.floor(Number(it.may_man)).toLocaleString('vi-VN')}`);
    $('inventoryDetailBody').innerHTML=`<b>${socialEsc(it.pham_cap_ten || '')} · ${socialEsc(it.do_tinh_khiet_ten || '')}</b><br><br>${socialEsc(String(it.mo_ta || 'Vật phẩm chưa có mô tả.')).replace(/\r?\n/g,'<br>')}<br><br><span class="muted">${socialEsc(stat.join(' · ') || 'Không có chỉ số cộng thêm')}<br>Số lượng: ${Number(it.qty||1).toLocaleString('vi-VN')}</span>`;
    const isEquipment = Number(it.type) >= 1 && Number(it.type) <= 6;
    if ($('inventoryEquipBtn')) {
        $('inventoryEquipBtn').classList.toggle('hidden', !isEquipment || !!it.equipped);
        $('inventoryEquipBtn').textContent = it.equipped ? '✅ Đang trang bị' : '⚔️ Trang bị';
    }
    if ($('inventoryUseBtn')) {
        const usable = inventoryItemUsable(it);
        $('inventoryUseBtn').classList.toggle('hidden', !usable);
        $('inventoryUseBtn').textContent = it.loai === 'dan_phuong' ? '📜 Học Đan Phương' : 'Sử dụng';
    }
    if ($('discardInventoryBtn')) $('discardInventoryBtn').classList.toggle('hidden', !!it.equipped || Number(it.type) === 8 || Number(it.id_vp)===900001);
    $('inventoryDetailModal')?.classList.remove('hidden');
}
function closeInventoryDetail(){ $('inventoryDetailModal')?.classList.add('hidden'); __selectedInventoryItem=null; }
async function equipSelectedInventoryItem(){
    const it = __selectedInventoryItem;
    if (!it) return;
    const equipKey = it.id ?? it.vp_key ?? it.id_vp;
    closeInventoryDetail();
    await equip(equipKey);
}
async function useSelectedInventoryItem(){
    const it = __selectedInventoryItem;
    if (!it) return;
    const useKey = it.vp_key ?? it.id ?? it.id_vp;
    closeInventoryDetail();
    await useInventoryItem(String(useKey));
}
async function discardSelectedInventoryItem(){
    const it=__selectedInventoryItem; if(!it) return;
    if(!(await ttConfirm({title:'Vứt bỏ vật phẩm', message:`Vứt bỏ ${it.ten} x${Number(it.qty||1).toLocaleString('vi-VN')}? Vật phẩm sẽ mất vĩnh viễn, không thể hoàn tác.`, confirmText:'Vứt bỏ', danger:true, hold:true}))) return;
    const discardKey = it.id ?? it.vp_key ?? it.id_vp;
    try{ const r=await api('/api/inventory/discard/'+encodeURIComponent(discardKey),{method:'POST'}); toast(r.message); closeInventoryDetail(); await loadInventory(); }
    catch(e){ toast(e.message,true); }
}

function openChangePassword(){
    ['currentPasswordInput','newPasswordInput','confirmPasswordInput'].forEach(id=>{if($(id)) $(id).value='';});
    $('changePasswordModal')?.classList.remove('hidden');
}
function closeChangePassword(){ $('changePasswordModal')?.classList.add('hidden'); }
async function submitChangePassword(){
    const current_password=String($('currentPasswordInput')?.value||'');
    const new_password=String($('newPasswordInput')?.value||'');
    const confirm_password=String($('confirmPasswordInput')?.value||'');
    if(!current_password || !new_password) return toast('Hãy nhập đầy đủ mật khẩu.',true);
    if(new_password.length<4) return toast('Mật khẩu mới phải có ít nhất 4 ký tự.',true);
    if(new_password!==confirm_password) return toast('Nhập lại mật khẩu mới không khớp.',true);
    try{
        const r=await api('/api/account/change-password',{method:'POST',body:JSON.stringify({current_password,new_password})});
        closeChangePassword(); localStorage.removeItem('tt_token'); token=''; alert(r.message || 'Đổi mật khẩu thành công. Hãy đăng nhập lại.'); location.reload();
    }catch(e){toast(e.message,true);}
}

let __skillLoadoutData = null, __skillLoadoutTab = 'chu_dong', __equipmentInventory = [];
let __congPhapData = null, __congPhapHe = 'hoa';
let __skillOpenKey = '', __congPhapOpenId = null;
const __skillCatOrder = ['chu_dong','bi_dong','tam_phap','than_thong'];
const __skillCatMeta = {
    chu_dong:{name:'Chủ Động',icon:'⚔️'}, bi_dong:{name:'Bị Động',icon:'🌟'},
    tam_phap:{name:'Tâm Pháp',icon:'☯'}, than_thong:{name:'Thần Thông',icon:'🌌'}
};
const __elementMeta = {
    kim:{name:'Kim',icon:'⚔️'},moc:{name:'Mộc',icon:'🌿'},thuy:{name:'Thủy',icon:'💧'},
    hoa:{name:'Hỏa',icon:'🔥'},tho:{name:'Thổ',icon:'⛰️'},vo:{name:'Vô',icon:'☯'}
};
function equipSlotId(slot) { return 'equip-' + String(slot || '').replaceAll(' ', '-') }
function skillCategoryMeta(cat){ return __skillCatMeta[String(cat)] || {name:'Kỹ Năng',icon:'✨'} }
function elementMeta(he){ return __elementMeta[String(he||'vo').toLowerCase()] || __elementMeta.vo }
function v68Pct(n){ const x=Number(n||0); return (Math.round(x*10)/10).toLocaleString('vi-VN')+'%' }
function v68ProgressBar(value,max,label=''){
    const v=Math.max(0,Number(value||0)), m=Math.max(0,Number(max||0)); const pct=m>0?Math.min(100,v/m*100):100;
    return `<div class="v68-progress"><div style="width:${pct}%"></div></div><small>${label || `${v.toLocaleString('vi-VN')} / ${m.toLocaleString('vi-VN')}`}</small>`;
}
async function loadEquipmentPage() {
    if (!token) return;
    try {
        const [inv, skills] = await Promise.all([api('/api/inventory'), api('/api/skills/loadout')]);
        __equipmentInventory = inv.items || [];
        const equipped = __equipmentInventory.filter(x => x.equipped);
        for (const slot of ['Đầu Khôi', 'Vũ Khí', 'Giáp', 'Hộ Uyển', 'Hài', 'Pháp Bảo']) {
            const el = $(equipSlotId(slot)); if (!el) continue;
            const it = equipped.find(x => x.slot === slot);
            el.innerHTML = it ? `<span class="equip-icon">${itemIcon(it.slot)}</span><b>${socialEsc(it.ten)}${it.enhance ? ' +' + Number(it.enhance) : ''}</b><small style="color:${it.do_tinh_khiet_mau || '#f4f4f4'}">${socialEsc(it.pham_cap_ten || '')}</small>` : '<span class="equip-empty">＋</span><small>Trống</small>';
            el.classList.toggle('filled', !!it);
            el.onclick = () => openEquipmentPicker(slot); el.title = `Chọn ${slot}`; el.setAttribute('role', 'button');
        }
        if ($('equipmentName')) $('equipmentName').textContent = player?.name || player?.ten || $('name')?.textContent || 'Đạo Hữu';
        __skillLoadoutData = skills;
        renderSkillSummary(skills);
    } catch (e) { if ($('skillLoadoutSummary')) $('skillLoadoutSummary').textContent = e.message }
}
function renderSkillSummary(d){
    d=d||{}; const counts=d.counts||{}, limits=d.limits||{};
    if ($('skillLoadoutSummary')) $('skillLoadoutSummary').innerHTML = __skillCatOrder.map(cat=>{
        const m=skillCategoryMeta(cat); return `${m.icon} <b>${m.name}</b> ${Number(counts[cat]||0)}/${Number(limits[cat]||0)}`;
    }).join(' · ');
}
function openEquipmentPicker(slot) {
    const modal = $('equipmentPickerModal'), grid = $('equipmentPickerGrid'); if (!modal || !grid) return;
    $('equipmentPickerTitle').textContent = `Chọn ${slot}`;
    const rows = (__equipmentInventory || []).filter(x => !x.equipped && x.slot === slot && Number(x.qty || 0) > 0);
    grid.innerHTML = rows.length ? rows.map(i => `<div class="item"><div class="icon">${itemIcon(i.slot)}</div><h4>${socialEsc(i.ten)}${i.enhance ? ' +' + Number(i.enhance) : ''}</h4><span style="color:${i.do_tinh_khiet_mau || '#f4f4f4'}">${socialEsc(i.pham_cap_ten || '')} · ${socialEsc(i.slot)}</span><p>Chiến lực +${Math.floor(Number(i.atk || 0))} · Phòng ngự +${Math.floor(Number(i.def || 0))} · Khí huyết +${Math.floor(Number(i.hp || 0))}</p><footer><span>x${Number(i.qty || 1)}</span><button class="blue small" onclick="equipFromPicker('${String(i.id).replace(/'/g, "\\'")}')">Trang bị</button></footer></div>`).join('') : ttEmpty('Không có trang bị phù hợp trong Nhẫn Không Gian.', 'Trang bị rơi ra khi Lịch Luyện, đi Bí Cảnh hoặc Luyện Khí.');
    modal.classList.remove('hidden');
}
function closeEquipmentPicker() { $('equipmentPickerModal')?.classList.add('hidden') }
async function equipFromPicker(id) {
    try { const r = await api('/api/equip/' + encodeURIComponent(id), { method: 'POST' }); player = r.player; renderPlayer(); toast(r.message); closeEquipmentPicker(); await loadEquipmentPage(); }
    catch (e) { toast(e.message, true) }
}

async function openSkillLoadout() {
    try {
        __skillLoadoutData = await api('/api/skills/loadout');
        $('skillLoadoutModal')?.classList.remove('hidden');
        renderSkillLoadoutTab(__skillLoadoutTab);
    } catch (e) { toast(e.message, true) }
}
function closeSkillLoadout() { $('skillLoadoutModal')?.classList.add('hidden') }
function v68CompactName(name, maxLen = 36) {
    const text = String(name || '').trim();
    if (text.length <= maxLen) return text;
    return text.slice(0, Math.max(12, maxLen - 1)).trimEnd() + '…';
}
function v68ToggleSkillAccordion(el, key) {
    if (!el) return;
    if (el.open) {
        __skillOpenKey = String(key || '');
        document.querySelectorAll('#skillLoadoutGrid .v68-skill-accordion[open]').forEach(other => {
            if (other !== el) other.removeAttribute('open');
        });
    } else if (__skillOpenKey === String(key || '')) {
        __skillOpenKey = '';
    }
}
function renderSkillLoadoutTab(type) {
    const cat=__skillCatOrder.includes(String(type))?String(type):'chu_dong'; __skillLoadoutTab=cat;
    const d=__skillLoadoutData||{skills:[],counts:{},limits:{}}; const counts=d.counts||{}, limits=d.limits||{};
    document.querySelectorAll('[data-skill-tab]').forEach(b=>{ const active=b.dataset.skillTab===cat; b.classList.toggle('blue',active); b.classList.toggle('ghost',!active); });
    if ($('skillLoadoutCounts')) $('skillLoadoutCounts').innerHTML=__skillCatOrder.map(k=>{const m=skillCategoryMeta(k);return `<div class="${k===cat?'active':''}"><small>${m.icon} ${m.name}</small><b>${Number(counts[k]||0)}/${Number(limits[k]||0)}</b></div>`}).join('');
    const rows=(d.skills||[]).filter(x=>String(x.phan_loai||'chu_dong')===cat);
    const grid=$('skillLoadoutGrid'); if(!grid)return;
    grid.innerHTML=rows.length?rows.map(x=>{
        const e=elementMeta(x.he_ky_nang), lvl=Number(x.cap_do||1), maxLvl=Number(x.max_cap_do||10), exp=Number(x.exp_ky_nang||0), expNeed=Number(x.exp_can||0);
        const mastery=Number(x.do_thuan_thuc||0), masteryNeed=Number(x.thuan_thuc_can||0);
        const powerBase=Number(x.thong_so_goc??x.thong_so??0), powerNow=Number(x.thong_so||0);
        const catm=skillCategoryMeta(x.phan_loai);
        const safeKey=String(x.key||'').replace(/'/g,"\\'");
        const shortName=socialEsc(v68CompactName(x.ten, 34));
        const fullName=socialEsc(x.ten||'Kỹ Năng');
        const branch=x.nhanh_ten?`<span class="v68-chip branch">${socialEsc(x.nhanh_ten)}</span>`:'';
        const enlighten=x.co_the_linh_ngo?`<button class="gold small" onclick="enlightenSkill('${safeKey}')">🧠 Lĩnh Ngộ</button>`:'';
        const branchBtn=x.co_the_chon_nhanh?`<button class="blue small" onclick="openSkillBranchPicker('${safeKey}','${fullName.replace(/'/g,"\\'")}')">🌿 Chọn nhánh</button>`:'';
        const equipLimit=Number(limits[cat]||0);
        const needRoot=!x.equipped&&x.du_linh_can===false;
        const equipBtn=equipLimit<=0?`<span class="muted">Slot mở ở cảnh giới cao hơn</span>`:needRoot?`<button class="ghost small" disabled title="Cần Linh Căn: ${socialEsc(x.linh_can_can||'')}">Thiếu Linh Căn</button>`:`<button class="${x.equipped?'ghost':'purple'} small" onclick="toggleSkillLoadout('${safeKey}',${x.equipped?'false':'true'})">${x.equipped?'Tháo':'Trang bị'}</button>`;
        const statLine=Number(x.loai_kn||0)===0?`Uy lực ${powerBase} → <b>${powerNow}</b> · Nội năng ${Number(x.noinang_goc||0)} → <b>${Number(x.noinang||0)}</b> · Hồi ${Number(x.hoi_chieu_goc||0)} → <b>${Number(x.hoi_chieu||0)}</b> lượt`:`Hiệu quả ${powerBase} → <b>${powerNow}</b> · tự kích hoạt theo điều kiện`;
        const effectRows=(x.hieu_ung_chien_dau||[]).map(h=>`<li><b>${socialEsc(h.ten||h.key)}</b> · ${Number(h.ti_le_hien_tai_percent||0).toLocaleString('vi-VN')}% · ${Number(h.so_luot||1)} lượt${Number(h.stack_max||1)>1?` · tối đa ${Number(h.stack_max)} tầng`:''}<small>${socialEsc(h.mo_ta||'')}</small></li>`).join('');
        const combo=x.combo?`<div class="v68-combo-line"><b>🔗 ${socialEsc(x.combo.ten||'Combo')}</b><span>${socialEsc(x.combo.mo_ta||'')}</span></div>`:'';
        const manual=x.cong_phap?`<div class="v68-manual-line"><b>📖 ${socialEsc(x.cong_phap.ten||'Công Pháp')}</b><span>${socialEsc(x.cong_phap.pham_cap||'')} · Tầng ${Number(x.cong_phap.tang||0)}${x.cong_phap.kich_hoat?' · Tâm Pháp chính':''}</span></div>`:'';
        const mechanics=(effectRows||combo||manual)?`<details class="v68-skill-mechanics"><summary>☯ Cơ chế · hiệu ứng · combo</summary>${manual}${effectRows?`<ul>${effectRows}</ul>`:''}${combo}</details>`:'';
        const open=__skillOpenKey===String(x.key||'')?' open':'';
        return `<details class="v68-skill-accordion ${x.equipped?'equipped':''}" data-skill-key="${socialEsc(x.key||'')}"${open} ontoggle="v68ToggleSkillAccordion(this,'${safeKey}')">
            <summary class="v68-skill-summary">
                <span class="v68-skill-summary-main">
                    <span class="v68-skill-icon">${e.icon}</span>
                    <span class="v68-skill-title-wrap">
                        <b class="v68-skill-short-name" title="${fullName}">${shortName}</b>
                        <small>${e.name} · ${catm.name} · ${socialEsc(x.pham_cap_ky_nang||'Phàm')}${x.nhanh_ten?' · '+socialEsc(x.nhanh_ten):''}</small>
                    </span>
                </span>
                <span class="v68-skill-summary-side">
                    ${x.equipped?'<span class="v68-equipped-pill">Đang dùng</span>':''}
                    <b>Lv.${lvl}/${maxLvl}</b>
                    <i class="v68-accordion-arrow">⌄</i>
                </span>
            </summary>
            <div class="v68-skill-detail">
                <div class="v68-skill-detail-head">
                    <div><span class="v68-element ${socialEsc(x.he_ky_nang||'vo')}">${e.icon} ${e.name}</span> <span class="v68-chip">${catm.icon} ${catm.name}</span> <span class="v68-chip rarity">${socialEsc(x.pham_cap_ky_nang||'Phàm')}</span> ${branch}</div>
                    <span>${x.equipped?'<b class="v68-detail-equipped">ĐANG TRANG BỊ</b>':'<span class="muted">Chưa trang bị</span>'}</span>
                </div>
                <h4 class="v68-skill-full-name">${fullName}</h4>
                ${x.mo_ta?`<p class="v68-skill-desc">${socialEsc(x.mo_ta||'').replace(/\r?\n/g,'<br>')}</p>`:''}
                <div class="v68-skill-stats">${statLine}<br><span>🧬 Thể Chất ${Number(x.the_chat_skill_bonus_percent||0)>=0?'+':''}${v68Pct(x.the_chat_skill_bonus_percent)} · 📖 Công Pháp ${Number(x.cong_phap_bonus_percent||0)>=0?'+':''}${v68Pct(x.cong_phap_bonus_percent)}</span></div>
                ${mechanics}
                <div class="v68-skill-progress-grid">
                    <div><b>EXP Kỹ Năng</b>${v68ProgressBar(exp,expNeed,lvl>=maxLvl?'Đã đạt cấp tối đa':`${exp.toLocaleString('vi-VN')} / ${expNeed.toLocaleString('vi-VN')}`)}</div>
                    <div><b>Thuần Thục · ${socialEsc(x.bac_linh_ngo_ten||'Nhập Môn')}</b>${v68ProgressBar(mastery,masteryNeed,masteryNeed?`${mastery.toLocaleString('vi-VN')} / ${masteryNeed.toLocaleString('vi-VN')}`:'Phản Phác Quy Chân')}</div>
                </div>
                <footer class="v68-skill-detail-actions"><div class="v68-card-actions">${enlighten}${branchBtn}</div><div class="v68-card-actions">${equipBtn}</div></footer>
            </div>
        </details>`;
    }).join(''):'<p class="muted v68-empty-state">Chưa học kỹ năng thuộc nhóm này.</p>';
} 
async function toggleSkillLoadout(key, equipped) {
    try {
        const r = await api('/api/skills/loadout', { method: 'POST', body: JSON.stringify({ key, equipped }) });
        toast(r.message); __skillLoadoutData = await api('/api/skills/loadout'); renderSkillLoadoutTab(__skillLoadoutTab); renderSkillSummary(__skillLoadoutData); loadEquipmentPage();
    } catch (e) { toast(e.message, true) }
}
async function enlightenSkill(key){
    try{const r=await api('/api/skills/linh-ngo',{method:'POST',body:JSON.stringify({key})});toast(`${r.message}${r.ti_le?` · Tỷ lệ ${r.ti_le}%`:''}`,!r.success);__skillLoadoutData=await api('/api/skills/loadout');renderSkillLoadoutTab(__skillLoadoutTab);if(!$('congPhapModal')?.classList.contains('hidden'))await loadCongPhapElement(__congPhapHe);}
    catch(e){toast(e.message,true)}
}
function openSkillBranchPicker(key,name){
    const old=$('skillBranchModal'); if(old)old.remove();
    const modal=document.createElement('div');modal.id='skillBranchModal';modal.className='simple-modal';
    modal.innerHTML=`<div class="simple-modal-backdrop" onclick="this.parentElement.remove()"></div><div class="simple-modal-card glass panel v68-branch-modal"><div class="section-title"><span>Chọn nhánh · ${socialEsc(name)}</span><button class="ghost small popup-x" onclick="document.getElementById('skillBranchModal')?.remove()">✕</button></div><p class="muted">Nhánh đã chọn là vĩnh viễn cho kỹ năng này.</p><div id="skillBranchChoices" class="v68-branch-grid"><p class="muted">Đang tải...</p></div></div>`;
    document.body.appendChild(modal);
    api('/api/skills/branches').then(r=>{const box=$('skillBranchChoices');if(!box)return;const br=r.branches||{};box.innerHTML=Object.entries(br).map(([k,v])=>`<button class="v68-branch-choice" onclick="chooseSkillBranch('${String(key).replace(/'/g,"\\'")}','${k}')"><b>${socialEsc(v.ten||k)}</b><span>${socialEsc(v.mo_ta||'')}</span></button>`).join('')}).catch(e=>toast(e.message,true));
}
async function chooseSkillBranch(key,branch){
    try{const r=await api('/api/skills/branch',{method:'POST',body:JSON.stringify({key,branch})});toast(r.message);$('skillBranchModal')?.remove();__skillLoadoutData=await api('/api/skills/loadout');renderSkillLoadoutTab(__skillLoadoutTab);if(!$('congPhapModal')?.classList.contains('hidden'))await loadCongPhapElement(__congPhapHe);}
    catch(e){toast(e.message,true)}
}

async function openCongPhap(he){
    __congPhapHe=he&&__elementMeta[he]?he:(__congPhapHe||'hoa'); $('congPhapModal')?.classList.remove('hidden'); await loadCongPhapElement(__congPhapHe);
}
function closeCongPhap(){ $('congPhapModal')?.classList.add('hidden') }
async function loadCongPhapElement(he){
    __congPhapHe=__elementMeta[he]?he:'vo'; document.querySelectorAll('[data-cp-he]').forEach(b=>{const a=b.dataset.cpHe===__congPhapHe;b.classList.toggle('gold',a);b.classList.toggle('ghost',!a)});
    if($('congPhapContent'))$('congPhapContent').innerHTML='<p class="muted">Đang tải cây Công Pháp...</p>';
    try{__congPhapData=await api('/api/cong-phap?he='+encodeURIComponent(__congPhapHe));renderCongPhap();}catch(e){if($('congPhapContent'))$('congPhapContent').innerHTML=`<p class="error">${socialEsc(e.message)}</p>`}
}
function v68ToggleManualAccordion(el, manualId) {
    if (!el) return;
    const id=Number(manualId||0);
    if (el.open) {
        __congPhapOpenId=id;
        document.querySelectorAll('#congPhapContent .v68-manual[open]').forEach(other=>{
            if (other!==el) other.removeAttribute('open');
        });
    } else if (__congPhapOpenId===id) {
        __congPhapOpenId=null;
    }
}
function renderCongPhap(){
    const d=__congPhapData||{};if($('congPhapPoints'))$('congPhapPoints').textContent=Number(d.diem_linh_ngo||0).toLocaleString('vi-VN');
    const sl=d.slots||{};if($('congPhapSlots'))$('congPhapSlots').textContent=`CĐ ${sl.chu_dong||0} · BĐ ${sl.bi_dong||0} · TP ${sl.tam_phap||0} · TT ${sl.than_thong||0}`;
    const content=$('congPhapContent');if(!content)return;const manuals=d.cong_phap||[];
    if(!manuals.length){content.innerHTML='<p class="muted v68-empty-state">Chưa có Công Pháp thuộc hệ này.</p>';return}
    content.innerHTML=manuals.map(cp=>{
        const e=elementMeta(cp.he);const pct=Number(cp.exp_can||0)>0?Math.min(100,Number(cp.exp||0)/Number(cp.exp_can||1)*100):100;
        const groups={};(cp.nodes||[]).forEach(n=>(groups[Number(n.tang_yeu_cau||1)]??=[]).push(n));
        const tree=Object.keys(groups).sort((a,b)=>Number(a)-Number(b)).map(t=>{
            const rows=groups[t];const learned=rows.filter(x=>x.da_hoc).length;
            return `<details class="v68-tree-tier"><summary><span>Tầng ${t}</span><small>${learned}/${rows.length} kỹ năng đã lĩnh ngộ</small></summary><div class="v68-tree-nodes">${rows.map(n=>renderCongPhapNode(n,cp)).join('')}</div></details>`;
        }).join('');
        const active=cp.kich_hoat?'<span class="v68-chip active">☯ TÂM PHÁP CHÍNH</span>':'';
        const activate=cp.da_hoc&&!cp.kich_hoat?`<button class="gold small" onclick="activateCongPhap(${Number(cp.id)})">Chọn làm Công Pháp chính</button>`:'';
        const state=cp.da_hoc?`Tầng <b>${Number(cp.tang||1)}/${Number(cp.max_tang||15)}</b>`:'<b>Chưa nhập môn</b>';
        const learnedCount=(cp.nodes||[]).filter(n=>n.da_hoc).length,totalCount=(cp.nodes||[]).length;
        const open=Number(__congPhapOpenId)===Number(cp.id)?' open':'';
        const shortName=socialEsc(v68CompactName(cp.ten, 38));
        const fullName=socialEsc(cp.ten||'Công Pháp');
        return `<details class="v68-manual ${cp.da_hoc?'learned':'locked'}"${open} ontoggle="v68ToggleManualAccordion(this,${Number(cp.id)})">
            <summary class="v68-manual-summary">
                <span class="v68-manual-summary-main"><span class="v68-manual-icon">${e.icon}</span><span><b title="${fullName}">${shortName}</b><small>${e.name} · ${cp.da_hoc?`Tầng ${Number(cp.tang||1)}/${Number(cp.max_tang||15)}`:'Chưa nhập môn'} · ${learnedCount}/${totalCount} kỹ năng</small></span></span>
                <span class="v68-manual-summary-side">${cp.kich_hoat?'<span class="v68-equipped-pill">Tâm pháp chính</span>':''}<i class="v68-accordion-arrow">⌄</i></span>
            </summary>
            <div class="v68-manual-body">
                <div class="v68-manual-head"><div><span class="v68-element ${socialEsc(cp.he||'vo')}">${e.icon} ${e.name}</span> ${active}<h3>${fullName}</h3>${cp.mo_ta?`<p>${socialEsc(cp.mo_ta||'')}</p>`:''}</div><div class="v68-manual-state">${state}${activate}</div></div>
                ${cp.da_hoc?`<div class="v68-manual-exp"><span>EXP Công Pháp ${Number(cp.exp||0).toLocaleString('vi-VN')} / ${Number(cp.exp_can||0).toLocaleString('vi-VN')}</span><div class="v68-progress"><div style="width:${pct}%"></div></div><small>Bonus tầng: +${v68Pct(cp.bonus?.skill_power_percent||0)} uy lực · -${v68Pct(cp.bonus?.mana_reduce_percent||0)} Nội năng</small></div>`:'<p class="muted">Đọc một Bí Tịch thuộc Công Pháp này để nhập môn. Sau đó có thể dùng Điểm Lĩnh Ngộ mở node trên cây.</p>'}
                <div class="v68-tree">${tree}</div>
            </div>
        </details>`;
    }).join('');
}
function renderCongPhapNode(n,cp){
    const cat=skillCategoryMeta(n.phan_loai),e=elementMeta(n.he_ky_nang);const req=[];
    if(n.prerequisite_key)req.push(`Tiền đề: ${socialEsc(n.prerequisite_ten||n.prerequisite_key)}`);req.push(`Công Pháp tầng ${Number(n.tang_yeu_cau||1)}`);req.push(`${Number(n.diem_linh_ngo||1)} Điểm Lĩnh Ngộ`);
    // Kỹ năng bị phong ấn (ngừng cho học mới): hiện mờ, không có nút mở.
    if(n.bi_phong_an)return `<article class="v68-tree-node locked"><div class="v68-node-status">⛔</div><div><b>${socialEsc(n.ten)}</b><small>${e.icon} ${e.name} · ${cat.icon} ${cat.name}</small><p>Đã bị phong ấn, không thể lĩnh ngộ thêm.</p></div></article>`;
    const canUnlock=cp.da_hoc&&!n.da_hoc&&Number(cp.tang||0)>=Number(n.tang_yeu_cau||1);
    if(n.da_hoc){return `<article class="v68-tree-node learned"><div class="v68-node-status">✓</div><div><b>${socialEsc(n.ten)}</b><small>${e.icon} ${e.name} · ${cat.icon} ${cat.name} · ${socialEsc(n.pham_cap_ky_nang||'Phàm')} · Lv.${Number(n.cap_do||1)} · ${socialEsc(n.bac_linh_ngo_ten||'Nhập Môn')}</small><p>${socialEsc(n.mo_ta||'')}</p></div><div class="v68-node-side">${n.nhanh?`<span class="v68-chip branch">${socialEsc(n.nhanh)}</span>`:''}</div></article>`}
    return `<article class="v68-tree-node locked"><div class="v68-node-status">🔒</div><div><b>${socialEsc(n.ten)}</b><small>${e.icon} ${e.name} · ${cat.icon} ${cat.name} · ${socialEsc(n.pham_cap_ky_nang||'Phàm')}</small><p>${req.join(' · ')}</p></div><div class="v68-node-side"><button class="${canUnlock?'gold':'ghost'} small" ${canUnlock?'':'disabled'} onclick="unlockCongPhapNode('${String(n.ky_nang_key).replace(/'/g,"\\'")}')">Lĩnh Ngộ</button></div></article>`;
}
async function unlockCongPhapNode(key){
    try{const r=await api('/api/cong-phap/unlock',{method:'POST',body:JSON.stringify({key})});toast(r.message);await loadCongPhapElement(__congPhapHe);__skillLoadoutData=await api('/api/skills/loadout');renderSkillSummary(__skillLoadoutData);}catch(e){toast(e.message,true)}
}
async function activateCongPhap(manualId){
    try{const r=await api('/api/cong-phap/activate',{method:'POST',body:JSON.stringify({manual_id:Number(manualId)})});toast(r.message);await loadCongPhapElement(__congPhapHe);__skillLoadoutData=await api('/api/skills/loadout');renderSkillSummary(__skillLoadoutData);}catch(e){toast(e.message,true)}
}

// ===== Chibi chiến đấu 3 ảnh riêng, LEFT / RIGHT + NAM / NỮ =====
// gioi_tinh: 0 = Nam, 1 = Nữ.
// Asset cần có trong /static/assets/:
// chibi-left-idle-nam.png,   chibi-left-attack-nam.png,   chibi-left-skill-nam.png
// chibi-right-idle-nam.png,  chibi-right-attack-nam.png,  chibi-right-skill-nam.png
// chibi-left-idle-nu.png,    chibi-left-attack-nu.png,    chibi-left-skill-nu.png
// chibi-right-idle-nu.png,   chibi-right-attack-nu.png,   chibi-right-skill-nu.png
const __battleChibiTimers = new Map();

function battleGenderSuffix(gender) {
    return Number(gender) === 1 ? 'nu' : 'nam';
}

function battleChibiImageUrl(side, state, gender) {
    const safeSide = side === 'right' ? 'right' : 'left';
    const safeState = ['idle', 'attack', 'skill'].includes(state) ? state : 'idle';
    return `/static/assets/chibi-${safeSide}-${safeState}-${battleGenderSuffix(gender)}.webp`;
}

function getBattleChibiImage(target) {
    if (!target) return null;
    return target.classList?.contains('battle-character-image')
        ? target
        : (target.querySelector?.('.battle-character-image') || null);
}

function applyBattleChibiImage(img, state = 'idle', gender = 0) {
    if (!img) return;
    const side = img.classList.contains('chibi-right') ? 'right' : 'left';
    const normalizedGender = Number(gender) === 1 ? 1 : 0;
    img.dataset.gender = String(normalizedGender);
    img.classList.remove('chibi-state-idle', 'chibi-state-attack', 'chibi-state-skill');
    // Ép browser restart animation khi lặp liên tiếp cùng trạng thái.
    void img.offsetWidth;
    img.classList.add('chibi-state-' + state);
    img.style.backgroundImage = `url('${battleChibiImageUrl(side, state, normalizedGender)}')`;
}

function setBattleChibiGender(id, gender, state = null) {
    const wrap = $(id);
    if (!wrap) return;
    const img = getBattleChibiImage(wrap);
    if (!img) return;
    const normalizedGender = Number(gender) === 1 ? 1 : 0;
    wrap.dataset.gender = String(normalizedGender);
    const currentState = state ||
        (img.classList.contains('chibi-state-skill') ? 'skill' :
            img.classList.contains('chibi-state-attack') ? 'attack' : 'idle');
    applyBattleChibiImage(img, currentState, normalizedGender);
}

function setBattleChibiState(id, state = 'idle') {
    const wrap = $(id);
    if (!wrap) return;
    const img = getBattleChibiImage(wrap);
    if (!img) return;
    const gender = Number(wrap.dataset.gender ?? img.dataset.gender ?? player?.gioi_tinh ?? player?.gender ?? 0);
    applyBattleChibiImage(img, state, gender);
}

function syncPlayerBattleChibis() {
    const gender = Number(player?.gioi_tinh ?? player?.gender ?? 0);
    setBattleChibiGender('pvePlayerChibi', gender, 'idle');
    setBattleChibiGender('dungeonPlayerAvatar', gender, 'idle');
    setBattleChibiGender('pvpMyChibi', gender, 'idle');

    // Nhân vật đứng ở trang Trang Bị không có id riêng.
    const equipmentImg = document.querySelector('.v24-chibi-equipment.battle-character-image');
    if (equipmentImg) applyBattleChibiImage(equipmentImg, 'idle', gender);
}

const __battleImpactTimers = new Map();
let __pvePlayerAnimUntil = 0;
let __battleAudioCtx = null;

function restartBattleEffect(el, classes) {
    if (!el || !classes?.length) return;
    for (const c of classes) el.classList.remove(c);
    void el.offsetWidth;
    for (const c of classes) el.classList.add(c);
}

function rememberBattleImpactTimer(key, timer) {
    const old = __battleImpactTimers.get(key);
    if (old) clearTimeout(old);
    __battleImpactTimers.set(key, timer);
}

function clearBattleImpactTimer(key) {
    const old = __battleImpactTimers.get(key);
    if (old) clearTimeout(old);
    __battleImpactTimers.delete(key);
}

function battleAnimationContext(sourceId) {
    switch (String(sourceId || '')) {
        case 'pvePlayerChibi':
            return { attackerId: 'pvePlayerFighter', targetId: 'pveEnemyFighter', direction: 'left' };
        case 'dungeonPlayerAvatar':
            return { attackerId: 'dungeonPlayerFighter', targetId: 'dungeonEnemyFighter', direction: 'left' };
        case 'pvpMyChibi':
            return { attackerId: 'pvpPlayerFighter', targetId: 'pvpEnemyFighter', direction: 'left' };
        case 'pvpEnemyChibi':
            return { attackerId: 'pvpEnemyFighter', targetId: 'pvpPlayerFighter', direction: 'right' };
        case 'pveEnemyChibi':
            // V108: yêu thú lao từ bên phải sang đánh người chơi.
            return { attackerId: 'pveEnemyFighter', targetId: 'pvePlayerFighter', direction: 'right' };
        default:
            return null;
    }
}

let __battleSfxGain = null;
function battleSfxOut(ctx) { return __battleSfxGain || ctx.destination; }
function battleAudioContext() {
    try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (!AudioCtx) return null;
        if (!__battleAudioCtx) {
            __battleAudioCtx = new AudioCtx();
            __battleSfxGain = __battleAudioCtx.createGain();
            __battleSfxGain.gain.value = ttSettings().sfxVol;
            __battleSfxGain.connect(__battleAudioCtx.destination);
        }
        if (__battleAudioCtx.state === 'suspended') __battleAudioCtx.resume().catch(() => {});
        return __battleAudioCtx;
    } catch (_) {
        return null;
    }
}

// Mở khóa Web Audio ngay từ tương tác người dùng đầu tiên.
// Nhờ vậy Skill vẫn có tiếng dù animation được phát sau khi chờ API trả về.
document.addEventListener('pointerdown', () => { battleAudioContext(); }, { passive: true, once: true });

function battleNoiseBurst(ctx, when, duration, volume, highpass = 250) {
    if (!ctx) return;
    const length = Math.max(1, Math.floor(ctx.sampleRate * duration));
    const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < length; i++) {
        const fade = 1 - (i / length);
        data[i] = (Math.random() * 2 - 1) * fade;
    }
    const src = ctx.createBufferSource();
    const filter = ctx.createBiquadFilter();
    const gain = ctx.createGain();
    filter.type = 'highpass';
    filter.frequency.setValueAtTime(highpass, when);
    gain.gain.setValueAtTime(Math.max(0.0001, volume), when);
    gain.gain.exponentialRampToValueAtTime(0.0001, when + duration);
    src.buffer = buffer;
    src.connect(filter);
    filter.connect(gain);
    gain.connect(battleSfxOut(ctx));
    src.start(when);
    src.stop(when + duration + 0.02);
}

function battleTone(ctx, when, fromHz, toHz, duration, volume, type = 'sine') {
    if (!ctx) return;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(fromHz, when);
    osc.frequency.exponentialRampToValueAtTime(Math.max(20, toHz), when + duration);
    gain.gain.setValueAtTime(Math.max(0.0001, volume), when);
    gain.gain.exponentialRampToValueAtTime(0.0001, when + duration);
    osc.connect(gain);
    gain.connect(battleSfxOut(ctx));
    osc.start(when);
    osc.stop(when + duration + 0.02);
}

function playBattleSfx(state = 'attack', phase = 'impact') {
    if (state !== 'attack' && state !== 'skill') return;
    if (ttSettings().sfxVol <= 0) return;
    const ctx = battleAudioContext();
    if (!ctx) return;
    const now = ctx.currentTime + 0.005;
    const isSkill = state === 'skill';

    if (phase === 'dash') {
        battleNoiseBurst(ctx, now, isSkill ? 0.14 : 0.09, isSkill ? 0.045 : 0.032, 700);
        battleTone(ctx, now, isSkill ? 880 : 700, isSkill ? 260 : 320, isSkill ? 0.13 : 0.09, isSkill ? 0.025 : 0.018, 'sawtooth');
        return;
    }

    if (phase === 'impact2') {
        battleNoiseBurst(ctx, now, isSkill ? 0.10 : 0.075, isSkill ? 0.055 : 0.040, 430);
        battleTone(ctx, now, isSkill ? 170 : 145, isSkill ? 72 : 80, isSkill ? 0.12 : 0.09, isSkill ? 0.050 : 0.036, 'square');
        return;
    }

    battleNoiseBurst(ctx, now, isSkill ? 0.16 : 0.11, isSkill ? 0.075 : 0.052, 300);
    battleTone(ctx, now, isSkill ? 230 : 185, isSkill ? 62 : 74, isSkill ? 0.16 : 0.12, isSkill ? 0.065 : 0.045, 'triangle');
    if (isSkill) battleTone(ctx, now + 0.015, 1080, 360, 0.16, 0.028, 'sawtooth');
}

function battleCollisionDistance(attacker, target) {
    if (!attacker || !target) return 150;
    const a = attacker.getBoundingClientRect();
    const t = target.getBoundingClientRect();
    const aCenter = a.left + a.width / 2;
    const tCenter = t.left + t.width / 2;
    const delta = tCenter - aCenter;
    // Hai "thẻ" đập trực tiếp vào nhau nhưng vẫn chừa một phần hình để nhìn thấy cả hai.
    const visibleGap = Math.max(18, Math.min(42, Math.round(Math.min(a.width, t.width) * 0.20)));
    const edgeDistance = Math.max(0, Math.abs(delta) - ((a.width + t.width) / 2) + visibleGap);
    return Math.max(72, Math.min(Math.abs(delta), edgeDistance));
}

function triggerBattleImpact(target, stage, ctx, isSkill, phase = 1) {
    if (!target) return;
    const hitClass = phase === 2 ? 'battle-hit-impact-second' : 'battle-hit-impact';
    target.classList.remove('battle-hit-impact', 'battle-hit-impact-second');
    restartBattleEffect(target, [hitClass]);
    if (stage) {
        const stageClass = isSkill ? 'battle-stage-impact-skill' : 'battle-stage-impact';
        restartBattleEffect(stage, [stageClass]);
        rememberBattleImpactTimer(`stage:${ctx.attackerId}:${phase}`, setTimeout(() => {
            stage.classList.remove('battle-stage-impact', 'battle-stage-impact-skill');
            clearBattleImpactTimer(`stage:${ctx.attackerId}:${phase}`);
        }, isSkill ? 470 : 380));
    }
    rememberBattleImpactTimer(`target:${ctx.targetId}:${phase}`, setTimeout(() => {
        target.classList.remove(hitClass);
        clearBattleImpactTimer(`target:${ctx.targetId}:${phase}`);
    }, isSkill ? 560 : 460));
}

function playBattleImpact(sourceId, state = 'attack', duration = 520) {
    if (state !== 'attack' && state !== 'skill') return;
    const ctx = battleAnimationContext(sourceId);
    if (!ctx) return;
    const attacker = $(ctx.attackerId);
    const target = $(ctx.targetId);
    const stage = attacker?.closest('.battle-stage') || target?.closest('.battle-stage') || null;
    const isSkill = state === 'skill';
    const dashClass = ctx.direction === 'right' ? 'battle-dash-right' : 'battle-dash-left';
    const modeClass = isSkill ? 'battle-dash-skill' : 'battle-dash-attack';

    // V100 · Cài đặt người chơi: bỏ qua hoạt ảnh hoặc tăng tốc x2.
    const ttCfg = ttSettings();
    if (ttCfg.skipAnim) { playBattleSfx(state, 'impact'); return; }
    const ttK = ttCfg.speed === 2 ? 0.5 : 1;
    // Nhịp mới: lao -> va chạm -> dừng rất ngắn -> chém/va lần 2 -> bật về.
    const totalDuration = (isSkill ? 980 : 820) * ttK;
    if (ctx.attackerId === 'pvePlayerFighter') __pvePlayerAnimUntil = performance.now() + totalDuration;
    const firstImpactDelay = (isSkill ? 315 : 265) * ttK;
    const secondImpactDelay = (isSkill ? 505 : 425) * ttK;

    if (attacker) {
        const collisionDistance = battleCollisionDistance(attacker, target);
        attacker.style.setProperty('--battle-dash-distance', `${collisionDistance}px`);
        restartBattleEffect(attacker, [dashClass, modeClass]);
        playBattleSfx(state, 'dash');
        rememberBattleImpactTimer(`attacker:${ctx.attackerId}`, setTimeout(() => {
            attacker.classList.remove('battle-dash-left', 'battle-dash-right', 'battle-dash-attack', 'battle-dash-skill');
            attacker.style.removeProperty('--battle-dash-distance');
            clearBattleImpactTimer(`attacker:${ctx.attackerId}`);
        }, totalDuration + 80));
    }

    if (target) {
        clearBattleImpactTimer(`target:${ctx.targetId}:first`);
        rememberBattleImpactTimer(`target:${ctx.targetId}:first`, setTimeout(() => {
            playBattleSfx(state, 'impact');
            triggerBattleImpact(target, stage, ctx, isSkill, 1);
        }, firstImpactDelay));

        clearBattleImpactTimer(`target:${ctx.targetId}:second`);
        rememberBattleImpactTimer(`target:${ctx.targetId}:second`, setTimeout(() => {
            playBattleSfx(state, 'impact2');
            triggerBattleImpact(target, stage, ctx, isSkill, 2);
        }, secondImpactDelay));
    }
}

function playBattleChibi(id, state = 'attack', duration = 520) {
    const wrap = $(id);
    if (!wrap) return;
    const oldTimer = __battleChibiTimers.get(id);
    if (oldTimer) clearTimeout(oldTimer);
    setBattleChibiState(id, state);
    playBattleImpact(id, state, duration);
    const ttCfg = ttSettings();
    const ttK = ttCfg.skipAnim ? 0.25 : (ttCfg.speed === 2 ? 0.5 : 1);
    const effectiveDuration = (state === 'skill' ? 980 : state === 'attack' ? 820 : Math.max(300, Number(duration) || 520)) * ttK;
    const timer = setTimeout(() => {
        setBattleChibiState(id, 'idle');
        __battleChibiTimers.delete(id);
    }, effectiveDuration);
    __battleChibiTimers.set(id, timer);
}

// Giữ tên hàm cũ để các vị trí cũ vẫn tương thích.
function playSwordSwing(id) {
    playBattleChibi(id, 'attack', 520);
}

async function equip(id) {
    try {
        let r = await api('/api/equip/' + id, {
            method: 'POST'
        });
        player = r.player;
        renderPlayer();
        toast(r.message);
        loadInventory()
    } catch (e) {
        toast(e.message, true)
    }
}
async function loadShop() {
    if (!token) return;
    try {
        let r = await api('/api/shop');
        $('shopGrid').innerHTML = r.items.map(i => `<div class="item"><div class="icon">${itemIcon(i.slot)}</div><h4>${i.ten}</h4><span style="color:${i.do_tinh_khiet_mau || '#f4f4f4'}">${i.pham_cap_ten || ''} · ${i.slot}</span><p>Chiến lực +${Math.floor(Number(i.atk || 0))} · Phòng ngự +${Math.floor(Number(i.def || 0))} · Khí huyết +${Math.floor(Number(i.hp || 0))}</p><footer><b>💎 ${i.price}</b><button class="gold small" onclick="buy('${i.key}')">Mua</button></footer></div>`).join('')
    } catch (e) {
        $('shopGrid').innerHTML = `<p class="muted">🏕️ ${e.message}</p>`
    }
}
async function buy(key) {
    try {
        let r = await api('/api/shop/buy', {
            method: 'POST',
            body: JSON.stringify({
                key
            })
        });
        player = r.player;
        renderPlayer();
        toast(r.message);
        loadInventory()
    } catch (e) {
        toast(e.message, true)
    }
}
let __rankType = 'tu_vi';
async function loadRank(type = __rankType) {
    if (!token) return;
    __rankType = String(type || 'tu_vi');
    ['TuVi','BiCanh','TienTai','TongMon'].forEach(k => { const el=$('rankTab'+k); if(el) el.classList.remove('active'); });
    const activeId={tu_vi:'rankTabTuVi',bi_canh:'rankTabBiCanh',tien_tai:'rankTabTienTai',tong_mon:'rankTabTongMon'}[__rankType];
    if(activeId && $(activeId)) $(activeId).classList.add('active');
    try {
        const r = await api('/api/leaderboard?type=' + encodeURIComponent(__rankType) + '&t=' + Date.now());
        const rows = Array.isArray(r.rows) ? r.rows : [];
        $('rankList').innerHTML = rows.length ? rows.map((x, i) => {
            const rank = Number.isFinite(Number(x.rank)) ? Number(x.rank) : i + 1;
            const name = socialEsc(x.name ?? x.ten ?? '');
            const admin = x.is_admin ? ' · Admin' : '';
            if (__rankType === 'bi_canh') return `<div class="rank${x.is_admin?' rank-admin':''}"><strong>#${rank}</strong><div><b>${name}${admin}</b><div class="muted">Vân Hải Cổ Cảnh</div></div><strong>Tầng ${Number(x.floor||0).toLocaleString('vi-VN')}</strong></div>`;
            if (__rankType === 'tien_tai') return `<div class="rank${x.is_admin?' rank-admin':''}"><strong>#${rank}</strong><div><b>${name}${admin}</b><div class="muted">Tổng tài sản quy đổi</div></div><strong>${Number(x.wealth||0).toLocaleString('vi-VN')} LT</strong></div>`;
            if (__rankType === 'tong_mon') return `<div class="rank"><strong>#${rank}</strong><div><b>${name}</b><div class="muted">Tông Môn cấp ${Number(x.level||1)} · ${Number(x.members||0)} thành viên</div></div><strong>${Number(x.exp||0).toLocaleString('vi-VN')} EXP</strong></div>`;
            return `<div class="rank${x.is_admin?' rank-admin':''}"><strong>#${rank}</strong><div><b>${name}${admin}</b><div class="muted">${socialEsc(x.realm||'')}</div></div><strong>${Number(x.exp||0).toLocaleString('vi-VN')} EXP</strong></div>`;
        }).join('') : `<div class="muted">${__rankType==='bi_canh'?'Chưa có ai đạt Bí Cảnh tầng 2 trở lên.':'Chưa có dữ liệu xếp hạng.'}</div>`;
    } catch (e) {
        console.error('[LEADERBOARD]', e);
        if ($('rankList')) $('rankList').innerHTML = `<div class="muted">Không tải được Thiên Bảng: ${socialEsc(e.message || '')}</div>`;
    }
}



// ===== V78 · Tutorial tương tác người chơi mới =====
// Bản thử nghiệm lưu trạng thái ở trình duyệt. Có thể reset bằng:
// localStorage.removeItem('tt_newbie_tutorial_v78')
const NEWBIE_TUTORIAL_KEY_PREFIX = 'tt_newbie_tutorial_v82';
function tutorialAccountId() {
    // Ưu tiên ID player nếu payload có trả về.
    const pid = player?.user_id ?? player?.id;
    if (pid !== undefined && pid !== null && String(pid) !== '') {
        return 'uid_' + String(pid);
    }

    // Username được lưu khi đăng nhập, ổn định giữa các lần refresh.
    const account = String(localStorage.getItem('tt_current_account') || '').trim().toLowerCase();
    if (account) return 'acc_' + account;

    // Fallback bằng Đạo hiệu. Đạo hiệu trong game là duy nhất.
    const characterName = String(player?.ten || player?.name || '').trim().toLowerCase();
    if (characterName) return 'char_' + characterName;

    // Không dùng "guest" chung cho mọi tài khoản nữa.
    return 'session_' + String(token || 'unknown').slice(0, 24);
}
function tutorialStorageKey(suffix='state') {
    return `${NEWBIE_TUTORIAL_KEY_PREFIX}:${tutorialAccountId()}:${suffix}`;
}
function tutorialGet(key, fallback=null) {
    try {
        const v=localStorage.getItem(tutorialStorageKey(key));
        return v===null ? fallback : JSON.parse(v);
    } catch(e) { return fallback; }
}
function tutorialSet(key, value) {
    try { localStorage.setItem(tutorialStorageKey(key), JSON.stringify(value)); } catch(e) {}
}
function tutorialMarkSeen(id) {
    const seen=tutorialGet('seen',[]);
    if (!seen.includes(id)) { seen.push(id); tutorialSet('seen',seen); }
}
let __tutorialStep = 0;
let __tutorialTarget = null;
let __tutorialRunning = false;
let __tutorialResizeTimer = 0;
let __tutorialMode = null; // basic | story | function
// Selector của bước đang chạy: trang vẽ lại (renderPlayer...) sẽ thay nút cũ bằng nút mới, cần tìm lại theo selector.
let __tutorialSelector = null;
// Một selector có thể khớp nhiều nút (vd. nút Tu luyện có ở cả trang Nhân Vật và Động Phủ): ưu tiên nút đang hiển thị.
function tutorialPickTarget(selector) {
    let all = [];
    try { all = [...document.querySelectorAll(selector)]; } catch (e) { return null; }
    return all.find(el => el.offsetParent !== null) || all[0] || null;
}

const NEWBIE_TUTORIAL_STEPS = [
    {
        selector: '.nav[data-page="quests"]',
        title: 'Bước 1 · Nhiệm Vụ',
        text: 'Mở Nhiệm Vụ để xem Lộ Trình Nhập Môn. Đây là tuyến hướng dẫn chính giúp bạn mở dần các hệ thống của game.',
        waitPage: 'quests'
    },
    {
        selector: '.nav[data-page="home"]',
        title: 'Bước 2 · Nhân Vật',
        text: 'Trang Nhân Vật hiển thị cảnh giới, chỉ số, Linh Căn và Thể Chất. Linh Căn/Thể Chất chỉ hiện gọn; bấm vào để xem chi tiết.',
        waitPage: 'home'
    },
    {
        selector: '#cultivationActions, #cultivationActionsPage',
        title: 'Bước 3 · Tu Luyện',
        text: 'Tu luyện để nhận Tu Vi. Đủ Tu Vi sẽ mở Thăng Tầng hoặc Đột Phá. Các đan phá cảnh chỉ hỗ trợ đột phá thường, không tăng tỷ lệ Độ Kiếp.',
        clickAdvance: true
    },
    {
        selector: '.nav[data-page="fight"]',
        title: 'Bước 4 · Lịch Luyện',
        text: 'Lịch Luyện dùng để đánh yêu thú, kiếm tài nguyên và rèn Kỹ Năng. Kỹ năng sử dụng trong chiến đấu sẽ tăng EXP và Độ Thuần Thục.',
        waitPage: 'fight'
    },
    {
        selector: '.nav[data-page="inventory"]',
        title: 'Bước 5 · Giới Chỉ',
        text: 'Giới Chỉ được chia tab Đan, Trang bị, Dược liệu, Khoáng vật, Tiền và Khác. Thẻ vật phẩm chỉ hiện thông tin ngắn; bấm vào mới xem công dụng đầy đủ.',
        waitPage: 'inventory'
    },
    {
        selector: '.nav[data-page="cultivate"]',
        title: 'Bước 6 · Động Phủ',
        text: 'Động Phủ là trung tâm phát triển lâu dài: Kỹ Năng, Công Pháp, Bế Quan, Luyện Đan, Luyện Khí, Cường Hóa và Bài Trí.',
        waitPage: 'cultivate'
    },
    {
        selector: '#page-cultivate button[onclick*="openSkillLoadout"]',
        title: 'Bước 7 · Kỹ Năng',
        text: 'Mở Kỹ Năng để quản lý 4 nhóm: Chủ Động, Bị Động, Tâm Pháp và Thần Thông. Bấm một kỹ năng để xem cấp, EXP, Thuần Thục, Lĩnh Ngộ, hiệu ứng và combo.',
        clickAdvance: true
    },
    {
        selector: '#page-cultivate button[onclick*="openCongPhap"]',
        title: 'Bước 8 · Công Pháp',
        text: 'Công Pháp có tầng, EXP và cây Lĩnh Ngộ riêng. Dùng Điểm Lĩnh Ngộ để mở node kỹ năng; chọn một Công Pháp chính để nhận bonus tương ứng.',
        clickAdvance: true
    },
    {
        selector: '#page-cultivate button[onclick*="openKyNgoCenter"]',
        title: 'Bước 9 · Kỳ Ngộ',
        text: 'Kỳ Ngộ xuất hiện ngẫu nhiên khi tu hành, chiến đấu, Bế Quan, Bí Cảnh, Phá Cảnh hoặc di chuyển. Lựa chọn sẽ ảnh hưởng Cơ Duyên, Khí Vận và Nghiệp Lực; một số nhân quả còn tiếp diễn thành chuỗi.',
        clickAdvance: true
    },
    {
        selector: '#page-cultivate button[onclick*="openThanHonCenter"]',
        title: 'Bước 10 · Thần Hồn',
        text: 'Từ Thần Du, Thức Hải được khai mở. Luyện Thần để tăng EXP và hồi Thần Thức; dùng Thần Thức Thăm Dò để tìm Linh Thạch, Cơ Duyên, Khí Vận hoặc Điểm Lĩnh Ngộ.',
        clickAdvance: true
    }
];

function shouldStartNewbieTutorial() {
    return !!token && !!player && tutorialGet('state','new') !== 'done';
}
function tutorialClearTarget() {
    if (__tutorialTarget) __tutorialTarget.classList.remove('tutorial-target-active');
    __tutorialTarget = null;
}
function tutorialFinish(skipped=false) {
    tutorialClearTarget();
    __tutorialRunning = false;
    __tutorialMode = null;
    tutorialSet('state','done');
    const root = $('newbieTutorial');
    if (root) root.classList.add('hidden');
    if (!skipped) toast('🎓 Hoàn tất hướng dẫn nhập môn!');
}
async function skipNewbieTutorial() {
    if (__tutorialMode === 'story') { storyTutorialStop(false); return; }
    if (__tutorialMode === 'function') { stopFunctionGuide(); return; }
    // Hộp xác nhận nằm dưới lớp hướng dẫn (z-index), nên tạm ẩn hướng dẫn trong lúc hỏi.
    const root = $('newbieTutorial');
    root?.classList.add('hidden');
    const ok = await ttConfirm({
        title: 'Tắt hướng dẫn nhập môn?',
        message: 'Bạn có thể xem lại bất cứ lúc nào ở nút “Hướng dẫn tân thủ”.',
        confirmText: 'Tắt hướng dẫn',
        cancelText: 'Tiếp tục học'
    });
    if (ok) { tutorialFinish(true); return; }
    if (__tutorialRunning) { root?.classList.remove('hidden'); tutorialPosition(); }
}
function tutorialAdvance() {
    if (!__tutorialRunning || __tutorialMode !== 'basic') return;
    __tutorialStep++;
    if (__tutorialStep >= NEWBIE_TUTORIAL_STEPS.length) return tutorialFinish(false);
    setTimeout(renderNewbieTutorialStep, 180);
}
// Mục tiêu đang bị một cửa sổ/bảng khác che (ví dụ modal vừa mở): không vẽ ô sáng lên chỗ trống.
function tutorialTargetCovered(el, r) {
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (!document.elementsFromPoint || x < 0 || y < 0 || x > window.innerWidth || y > window.innerHeight) return false;
    const root = $('newbieTutorial');
    const hit = document.elementsFromPoint(x, y).find(h => !(root && root.contains(h)));
    return !!hit && hit !== el && !el.contains(hit) && !hit.contains(el);
}
let __tutorialRevealAt = 0;
let __tutorialUserScrollAt = 0, __tutorialAutoScrollAt = 0;
['touchmove', 'wheel', 'keydown'].forEach(ev => window.addEventListener(ev, () => { __tutorialUserScrollAt = Date.now(); }, { passive: true, capture: true }));
function tutorialRerenderStep() {
    if (__tutorialMode === 'basic') renderNewbieTutorialStep();
    else if (__tutorialMode === 'story') renderStoryTutorial();
    else if (__tutorialMode === 'function') renderFunctionGuideStep();
}
function tutorialPosition() {
    if (!__tutorialRunning || !__tutorialTarget) return;
    if (!__tutorialTarget.isConnected || __tutorialTarget.offsetParent === null) {
        // Trang vừa vẽ lại khu vực chứa mục tiêu: bám sang nút mới cùng selector (không cuộn, không dựng lại bước).
        const fresh = __tutorialSelector ? tutorialPickTarget(__tutorialSelector) : null;
        if (fresh && fresh !== __tutorialTarget && fresh.offsetParent !== null) {
            __tutorialTarget.classList.remove('tutorial-target-active');
            __tutorialTarget = fresh;
            fresh.classList.add('tutorial-target-active');
        } else if (!__tutorialTarget.isConnected && !__tutorialSelector) {
            // Hướng dẫn chức năng (mục tiêu chọn theo nhiều quy tắc): dựng lại bước, có giới hạn tần suất.
            const now = Date.now();
            if (now > __tutorialRevealAt) { __tutorialRevealAt = now + 1200; tutorialRerenderStep(); }
            return;
        }
    }
    const gone = !__tutorialTarget.isConnected || __tutorialTarget.offsetParent === null;
    if (!gone) {
        // Mục tiêu nằm hẳn ngoài màn hình (lệnh cuộn lúc mở trang bị bố cục/trang khác hủy, hoặc nội dung phía trên
        // vừa dài ra): cuộn tới — nhưng chỉ khi người chơi không tự kéo trang trong 2,5 giây gần nhất.
        const rr = __tutorialTarget.getBoundingClientRect(), now = Date.now();
        if ((rr.bottom < 0 || rr.top > window.innerHeight) && now - __tutorialUserScrollAt > 2500 && now > __tutorialAutoScrollAt) {
            __tutorialAutoScrollAt = now + 1500;
            __tutorialTarget.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
        }
    }
    if (gone) {
        const root = $('newbieTutorial'), hint = $('tutorialHint');
        if (__tutorialTarget.closest?.('#ttSidebar')) {
            // Người chơi chạm ra ngoài làm bảng menu đóng lại: mở lại đúng bảng chứa mục tiêu.
            // Đang mở bảng khác thì để yên cho người chơi xem, đóng bảng đó xong sẽ tự mở lại.
            const now = Date.now();
            if (now > __tutorialRevealAt && !document.body.classList.contains('tt-sheet-open')) {
                __tutorialRevealAt = now + 1200;
                tutorialRerenderStep();
            }
        } else {
            // Mục tiêu nằm ở trang khác: vẫn giữ hộp hướng dẫn, không tự kéo người chơi về trang cũ.
            root?.classList.add('tut-covered');
            if (hint) hint.textContent = 'Mục này nằm ở trang trước — quay lại để thấy ô sáng, hoặc bấm “Tiếp”.';
        }
        return;
    }
    const r = __tutorialTarget.getBoundingClientRect();
    const pad = 7;
    const root = $('newbieTutorial'), focus = $('tutorialFocus'), hand = $('tutorialHand'), bubble = $('tutorialBubble');
    if (!root || !focus || !hand || !bubble) return;
    const covered = tutorialTargetCovered(__tutorialTarget, r);
    root.classList.toggle('tut-covered', covered);
    const hint = $('tutorialHint');
    if (hint) hint.textContent = covered
        ? 'Đóng cửa sổ đang mở để thấy ô sáng, hoặc bấm “Tiếp”.'
        : 'Chạm vào ô sáng hoặc bấm “Tiếp” để sang bước sau.';

    // Không cho spotlight phình ra thành khung toàn màn hình.
    const maxW=Math.min(window.innerWidth-16, 720);
    const maxH=Math.min(window.innerHeight*0.28, 220);
    const fw=Math.min(Math.max(18,r.width+pad*2),maxW);
    const fh=Math.min(Math.max(18,r.height+pad*2),maxH);
    const fl=Math.max(4,Math.min(window.innerWidth-fw-4,r.left-pad));
    const ft=Math.max(4,Math.min(window.innerHeight-fh-4,r.top-pad));
    focus.style.left=fl+'px';
    focus.style.top=ft+'px';
    focus.style.width=fw+'px';
    focus.style.height=fh+'px';

    const bw = Math.min(330, window.innerWidth-28);
    let bx = Math.max(10, Math.min(window.innerWidth-bw-10, r.right + 18));
    let by = Math.max(10, Math.min(window.innerHeight-170, r.top));
    if (window.innerWidth < 760 || bx < r.right + 8) {
        bx = Math.max(10, Math.min(window.innerWidth-bw-10, r.left));
        by = r.bottom + 64;
        if (by > window.innerHeight-170) by = Math.max(10, r.top-160);
    }
    const vh = window.visualViewport ? window.visualViewport.height : window.innerHeight;
    const mobile = window.innerWidth <= 700;
    if (mobile) {
        // Mobile: hộp hướng dẫn nằm phía ĐỐI DIỆN mục tiêu (vị trí do CSS .tut-at-top/.tut-at-bottom quyết định,
        // vì các rule mobile cũ dùng !important nên style inline không thắng được).
        const atTop = (r.top + r.height / 2) >= vh * 0.5;
        bubble.classList.toggle('tut-at-top', atTop);
        bubble.classList.toggle('tut-at-bottom', !atTop);
        bubble.style.left = bubble.style.right = bubble.style.top = bubble.style.bottom = '';
    } else {
        bubble.classList.remove('tut-at-top', 'tut-at-bottom');
        bubble.style.right = 'auto';
        bubble.style.bottom = 'auto';
        bubble.style.left = bx + 'px';
        bubble.style.top = by + 'px';
    }

    // Bàn tay: ☝️ ngay dưới mục tiêu, hoặc 👇 ngay trên nếu phía dưới hết chỗ / bị hộp hướng dẫn che.
    const handH = mobile ? 34 : 44;
    const handX = Math.min(window.innerWidth - 48, Math.max(8, r.left + r.width / 2 - 18));
    const b = bubble.getBoundingClientRect();
    const hitsBubble = (y) => y < b.bottom && y + handH > b.top && handX < b.right && handX + 40 > b.left;
    const below = r.bottom + 4, above = r.top - handH - 2;
    const useBelow = (below + handH <= vh - 4 && !hitsBubble(below)) || above < 4 || hitsBubble(above);
    hand.textContent = useBelow ? '☝️' : '👇';
    hand.style.left = handX + 'px';
    hand.style.top = (useBelow ? below : above) + 'px';
}
// Theo dõi liên tục để ô sáng bám theo khi trang cuộn mượt, bảng menu trượt lên, hoặc modal mở/đóng.
setInterval(() => { if (__tutorialRunning) tutorialPosition(); }, 400);

// Chạm vào đúng mục tiêu đang được chỉ cũng tính là xác nhận bước này (giống bấm “Tiếp”).
let __tutorialClickLock = 0;
document.addEventListener('click', (e) => {
    // Chỉ tính cú chạm thật của người chơi: code game có chỗ tự gọi .click() lên nút menu (khôi phục trang...).
    if (!e.isTrusted) return;
    const target = __tutorialTarget;
    if (!__tutorialRunning || !target || !target.contains(e.target)) return;
    if ($('newbieTutorial')?.contains(e.target)) return;
    // Mục tiêu dự phòng là cả vùng nội dung lớn: không coi mọi cú chạm là xác nhận.
    const r = target.getBoundingClientRect();
    if (r.height > window.innerHeight * 0.5) return;
    const now = Date.now();
    if (now < __tutorialClickLock) return;
    __tutorialClickLock = now + 600;
    const mode = __tutorialMode;
    // Để nút tự xử lý click (mở trang/modal) trước rồi mới sang bước kế.
    setTimeout(() => {
        if (!__tutorialRunning || __tutorialMode !== mode) return;
        if (mode === 'basic') basicTutorialNext();
        else if (mode === 'story') storyTutorialNext();
        else if (mode === 'function') functionGuideNext();
    }, 60);
}, true);
function renderNewbieTutorialStep() {
    if (!__tutorialRunning || __tutorialMode !== 'basic') return;
    tutorialClearTarget();
    const step = NEWBIE_TUTORIAL_STEPS[__tutorialStep];
    if (!step) return tutorialFinish(false);
    tutorialMarkSeen(`basic_${__tutorialStep}`);

    if (window.ttRevealForSelector) ttRevealForSelector(step.selector);
    __tutorialSelector = step.selector;
    let target = tutorialPickTarget(step.selector);

    // Mục tiêu nằm trong một trang chưa mở (vd. nút Tu luyện ở trang Nhân Vật): tự mở đúng trang.
    const pageEl = target?.closest('.page');
    if (target && target.offsetParent === null && pageEl && !pageEl.classList.contains('active')) {
        openPage(pageEl.id.replace(/^page-/, ''));
        target = tutorialPickTarget(step.selector);
    }

    if (!target || target.offsetParent === null) {
        // Mục tiêu chưa hiển thị (bảng menu đang trượt, hoặc trạng thái nhân vật không có nút này).
        // Thử lại vài lần trong ~1,5 giây; sau đó vẫn HIỆN hộp hướng dẫn (không ô sáng) để người chơi đọc
        // và bấm “Tiếp” — trước đây hộp bị ẩn vô hạn, nhìn như hướng dẫn tự tắt.
        const stepAtStart = __tutorialStep;
        __tutorialMissingTries = __tutorialMissingStep === stepAtStart ? __tutorialMissingTries + 1 : 1;
        __tutorialMissingStep = stepAtStart;
        const root = $('newbieTutorial');
        const giveUp = __tutorialMissingTries >= 4;
        if (giveUp) tutorialShowWithoutTarget(step);
        else if (root) root.classList.add('hidden');
        setTimeout(() => {
            if (__tutorialRunning && __tutorialMode === 'basic' && __tutorialStep === stepAtStart) renderNewbieTutorialStep();
        }, giveUp ? 1500 : 350);
        return;
    }
    __tutorialMissingStep = -1;

    // Đưa nút vào vùng nhìn thấy trước khi đặt ngón tay/highlight.
    target.scrollIntoView({behavior:'smooth', block:'center', inline:'nearest'});
    __tutorialTarget = target;
    target.classList.add('tutorial-target-active');
    tutorialFillBasicBubble(step);
    const tutorialRoot = $('newbieTutorial');
    if (tutorialRoot) tutorialRoot.classList.remove('hidden', 'tut-covered');
    setTimeout(tutorialPosition,120); setTimeout(tutorialPosition,320); setTimeout(tutorialPosition,650);
}
let __tutorialMissingStep = -1, __tutorialMissingTries = 0;
// Hiện hộp hướng dẫn khi không có mục tiêu để chỉ (ẩn ô sáng + bàn tay, hộp đặt ở dưới/giữa màn hình).
function tutorialShowWithoutTarget(step) {
    const root = $('newbieTutorial'), bubble = $('tutorialBubble');
    if (!root || !bubble) return;
    tutorialFillBasicBubble(step);
    root.classList.remove('hidden');
    root.classList.add('tut-covered');
    const hint = $('tutorialHint');
    if (hint) hint.textContent = 'Mục này chưa hiển thị với nhân vật của bạn — bấm “Tiếp” để sang bước sau.';
    if (window.innerWidth <= 700) {
        bubble.classList.remove('tut-at-top');
        bubble.classList.add('tut-at-bottom');
        bubble.style.left = bubble.style.right = bubble.style.top = bubble.style.bottom = '';
    } else {
        bubble.classList.remove('tut-at-top', 'tut-at-bottom');
        const bw = Math.min(360, window.innerWidth - 24);
        bubble.style.right = 'auto';
        bubble.style.bottom = 'auto';
        bubble.style.left = Math.round((window.innerWidth - bw) / 2) + 'px';
        bubble.style.top = Math.max(80, Math.round(window.innerHeight * 0.55)) + 'px';
    }
}
function tutorialFillBasicBubble(step) {
    $('tutorialTitle').textContent = step.title;
    $('tutorialText').textContent = step.text;
    $('tutorialProgress').textContent = `${__tutorialStep+1}/${NEWBIE_TUTORIAL_STEPS.length}`;
    $('tutorialProgress')?.parentElement?.querySelector('.story-tutorial-nav')?.classList.add('hidden');
    $('tutorialProgress')?.parentElement?.querySelector('.function-guide-nav')?.classList.add('hidden');

    // Chạm vào mục tiêu hoặc bấm “Tiếp” đều sang bước kế (xem listener click ở trên).
    const actions=$('tutorialProgress')?.parentElement;
    if(actions){
        let nav=actions.querySelector('.basic-tutorial-nav');
        if(!nav){
            nav=document.createElement('span');
            nav.className='basic-tutorial-nav';
            nav.innerHTML='<button class="ghost small" onclick="basicTutorialPrev()">←</button><button class="gold small" onclick="basicTutorialNext()">Tiếp →</button>';
            actions.insertBefore(nav,actions.lastElementChild);
        }
        nav.classList.remove('hidden');
        const next=nav.querySelector('button:last-child');
        if(next) next.textContent=__tutorialStep>=NEWBIE_TUTORIAL_STEPS.length-1?'Hoàn tất ✓':'Tiếp →';
    }
}
function startNewbieTutorial() {
    if (!shouldStartNewbieTutorial() || __tutorialRunning) return;
    __tutorialRunning = true;
    __tutorialMode = 'basic';
    __tutorialStep = 0;
    const root = $('newbieTutorial');
    if (root) root.classList.remove('hidden');
    setTimeout(renderNewbieTutorialStep, 350);
}
function basicTutorialNext(){
    if(!__tutorialRunning || __tutorialMode!=='basic') return;
    tutorialAdvance();
}
function basicTutorialPrev(){
    if(!__tutorialRunning || __tutorialMode!=='basic') return;
    __tutorialStep=Math.max(0,__tutorialStep-1);
    setTimeout(renderNewbieTutorialStep,120);
}
function tutorialOnPageOpened(name) {
    // V69: đổi trang chỉ cập nhật vị trí spotlight, không tự tiến bước.
    // Điều này giữ hướng dẫn mở cho tới khi người chơi chủ động bấm “Tiếp/Hoàn tất”.
    if (!__tutorialRunning) return;
    if(__tutorialMode==='basic') setTimeout(renderNewbieTutorialStep,140);
    else setTimeout(tutorialPosition,120);
}
window.addEventListener('resize', () => {
    clearTimeout(__tutorialResizeTimer);
    __tutorialResizeTimer = setTimeout(tutorialPosition, 80);
});
window.addEventListener('scroll', tutorialPosition, true);

function openPage(name) {
    document.querySelectorAll('.page').forEach(x => x.classList.remove('active'));
    const pg = $('page-' + name);
    if (!pg) {
        toast('Chức năng này chưa sẵn sàng.', true);
        return
    }
    pg.classList.add('active');
    rememberActivePage(name);
    document.querySelectorAll('.nav').forEach(x => x.classList.toggle('active', x.dataset.page === name));
    if (name === 'inventory') { loadInventory(); markQuestUiEvent('mo_gioi_chi'); }
    if (name === 'quests') loadQuestGuide();
    if (name === 'welfare') loadWelfare();
    if (name === 'events') loadEvents();
    if (name === 'cultivate') { loadEquipmentPage(); loadProfessionSummary(); loadTitles(); loadFirstJourney(); }
    if (name === 'shop') loadShop();
    if (name === 'rank') loadRank();
    if (name === 'resources') loadResources();
    if (name === 'dungeon') loadDungeon();
    if (name === 'sect') loadSect(); else stopSectRealtime();
    tutorialOnPageOpened(name);
}
document.querySelectorAll('.nav').forEach(b => b.onclick = () => openPage(b.dataset.page));
// V95 · Đồng bộ nền tiết kiệm mạng.
let __lastBackgroundRefreshAt = 0;
async function backgroundRefreshPlayer(force=false) {
    if (!token || document.hidden) return;
    const now = Date.now();
    if (!force && now - __lastBackgroundRefreshAt < 30000) return;
    __lastBackgroundRefreshAt = now;
    await refresh().catch(() => {});
}
setInterval(() => backgroundRefreshPlayer(false), 30000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) backgroundRefreshPlayer(false); });
window.addEventListener('focus', () => backgroundRefreshPlayer(false));
renderSavedAccounts();
boot();


function _renderDungeonBuffChoice(options) {
    const el = $('dungeonBuffChoice');
    if (!options || !options.length) { el.style.display = 'none'; el.innerHTML = ''; return; }
    const groupTen = { cong: ICON_SWORD + ' Công', thu: '🛡️ Thủ', dac_biet: '☯️ Đặc Biệt' };
    el.style.display = '';
    el.innerHTML = `<b>🌟 Chọn 1 Bí Cảnh Truyền Thừa để đi tiếp:</b><div class="dungeon-buff-options">` +
        options.map(o => `<button class="ghost dungeon-buff-btn" onclick="chooseDungeonBuff('${o.key}')">
        <b>[${groupTen[o.nhom] || o.nhom}] ${o.ten}</b><br><small>${o.mo_ta}</small>
      </button>`).join('') + `</div>`;
}

async function loadDungeon() {
    if (!token) return;
    try {
        const r = await api('/api/dungeon');
        const st = r.state,
            q = r.status;
        const buffLine = (r.active_buffs && r.active_buffs.length) ?
            `<br>🌟 Truyền thừa đang có: ${r.active_buffs.map(b => b.ten).join(', ')}` : '';
        const canbangLine = (r.can_bang && r.can_bang.deficit_ratio > 0) ?
            `<br>🤝 Buff cân bằng (trang bị dưới trung bình server): +${r.can_bang.atk_percent}% ATK, +${r.can_bang.hp_percent}% HP (chỉ trong Bí Cảnh)` : '';
        $('dungeonInfo').innerHTML = st.tang ?
            `<b>Đang ở tầng ${st.tang}/${r.max_floor}</b> · Huyễn thú ${st.quai}/${r.enemies_per_floor}<br>❤️ HP trong Bí Cảnh: ${st.player_hp} · 🎟️ Lượt còn hôm nay: ${q.luot_con_lai}<br>✨ Đã nhận: ${q.tu_vi_tich_luy.toLocaleString('vi-VN')} tu vi · ${q.linhthach_tich_luy.toLocaleString('vi-VN')} linh thạch${buffLine}${canbangLine}` :
            `<b>Bí Cảnh chưa bắt đầu</b><br>🎟️ Lượt còn hôm nay: ${q.luot_con_lai}/${2} · Tối đa ${r.max_floor} tầng · ${r.enemies_per_floor} huyễn thú/tầng.`;
        _renderDungeonBuffChoice(r.cho_di_tiep ? r.buff_options : null);
    } catch (e) {
        $('dungeonInfo').textContent = e.message
    }
}

async function chooseDungeonBuff(key) {
    try {
        let r = await api('/api/dungeon/choose-buff', { method: 'POST', body: JSON.stringify({ buff_key: key }) });
        toast(r.message);
        $('dungeonLog').textContent = r.message;
        _renderDungeonBuffChoice(null);
        await loadDungeon();
    } catch (e) {
        toast(e.message, true);
    }
}
async function startDungeon() {
    try {
        let r = await api('/api/dungeon/start', {
            method: 'POST'
        });
        toast(r.message);
        $('dungeonLog').textContent = r.message;
        await loadDungeon()
    } catch (e) {
        toast(e.message, true)
    }
}
async function fightDungeon() {
    try {
        let r = await api('/api/dungeon/fight', {
            method: 'POST'
        });
        let lines = (r.combat?.log || []).map(x => x.actor === 'player'
            ? `${ICON_SWORD} Bạn gây ${Number(x.damage || 0).toLocaleString('vi-VN')} sát thương${x.crit ? ' — BẠO KÍCH!' : ''}`
            : `👹 Huyễn thú gây ${Number(x.damage || 0).toLocaleString('vi-VN')} sát thương`);
        $('dungeonLog').innerHTML = `${esc(r.message)}<br><br>${lines.join('<br>')}`;
        toast(r.message, !r.win);
        if (r.cho_di_tiep) _renderDungeonBuffChoice(r.buff_options);
        await refresh();
        await loadDungeon();
    } catch (e) {
        toast(e.message, true);
        $('dungeonLog').textContent = e.message
    }
}
async function leaveDungeon() {
    try {
        let r = await api('/api/dungeon/leave', {
            method: 'POST'
        });
        toast(r.message);
        $('dungeonLog').textContent = r.message;
        await loadDungeon()
    } catch (e) {
        toast(e.message, true)
    }
}

let sectData = null;
let sectFeature = 'donate';
let __sectEventSource = null, __sectRealtimeId = 0, __sectRealtimeReloadTimer = 0;
function stopSectRealtime() { if (__sectEventSource) { __sectEventSource.close(); __sectEventSource = null; } __sectRealtimeId = 0; }
function ensureSectRealtime(sectId) {
    sectId = Number(sectId || 0); if (!token || !sectId) { stopSectRealtime(); return }
    if (__sectEventSource && __sectRealtimeId === sectId) return;
    stopSectRealtime(); __sectRealtimeId = sectId;
    const es = new EventSource('/api/sect/events?token=' + encodeURIComponent(token)); __sectEventSource = es;
    es.addEventListener('sect_update', () => { clearTimeout(__sectRealtimeReloadTimer); __sectRealtimeReloadTimer = setTimeout(() => { if ($('page-sect')?.classList.contains('active')) loadSect(); }, 30) });
    es.onerror = () => { };
}
async function openSectRanking(searchValue) {
    try {
        const q = searchValue !== undefined ? String(searchValue || '').trim() : String($('sectSearchInput')?.value || '').trim();
        const r = await api('/api/sect/ranking?limit=100&q=' + encodeURIComponent(q) + '&_=' + Date.now()); const g = $('sectRankingList');
        g.innerHTML = (r.rows || []).length ? r.rows.map((x, i) => `<div class="rank sect-ranking-row"><strong>#${i + 1}</strong><div><b>${socialEsc(x.name)}</b> <span style="color:${x.grade_color || '#e8ca8e'}">[${socialEsc(x.grade_name || '')}]</span><small>Tông chủ: ${socialEsc(x.owner)} · Cấp ${Number(x.level)} · ${Number(x.members)} thành viên · Tổng tiến độ ${Number(x.total_cultivation || 0).toLocaleString('vi-VN')}</small></div><div><strong>${Number(x.exp || 0).toLocaleString('vi-VN')} EXP</strong>${!r.in_sect ? `<button class="small blue" ${Number(r.join_cooldown_remaining || 0) > 0 ? 'disabled' : ''} onclick="joinSect(${x.id});closeSectRanking()">${x.require_approval ? 'Xin gia nhập' : 'Gia nhập'}</button>` : ''}</div></div>`).join('') : ttEmpty('Chưa có Tông Môn nào.', 'Hãy là người đầu tiên khai sơn lập phái.');
        $('sectRankModal')?.classList.remove('hidden');
    } catch (e) { toast(e.message, true) }
}
function closeSectRanking() { $('sectRankModal')?.classList.add('hidden') }
function fmtSectTime(sec) { sec = Math.max(0, parseInt(sec || 0)); const m = Math.floor(sec / 60), s = sec % 60; return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` }
function showSectFeature(name, btn) {
    sectFeature = name;
    document.querySelectorAll('#sectFeatureTabs button').forEach(x => x.classList.remove('active'));
    if (btn) btn.classList.add('active');
    ['Donate', 'Treasure', 'Formation', 'Chat'].forEach(k => $(`sect${k}Panel`)?.classList.add('hidden'));
    const map = { donate: 'sectDonatePanel', treasure: 'sectTreasurePanel', formation: 'sectFormationPanel', chat: 'sectChatPanel' };
    $(map[name])?.classList.remove('hidden');
}
function renderSectDonate(r) {
    const box = $('sectDonatePanel'); if (!box || !r.current) return;
    const disabled = r.current.donated_today ? 'disabled' : '';
    const curOpts = (r.currencies || []).map(c => `<option value="${c.vp_id}">${c.name} · đang có ${Number(c.amount || 0).toLocaleString('vi-VN')} · hệ số x${c.multiplier}</option>`).join('');
    box.innerHTML = `<h3 class="sub-title">💠 Đóng góp Tông Môn</h3>
    <p class="muted">Mỗi ngày chỉ được đóng góp 1 lần, chọn 1 trong 4 loại tiền tệ. Mức hợp lệ: 100 / 1.000 / 10.000.</p>
    ${r.current.donated_today ? '<div class="mode-info">Hôm nay bạn đã đóng góp. Hãy quay lại vào ngày mai.</div>' : ''}
    <div class="sect-form-row"><select id="sectDonateCurrency" ${disabled}>${curOpts}</select><select id="sectDonateAmount" ${disabled}><option value="100">100</option><option value="1000">1.000</option><option value="10000">10.000</option></select><button class="gold" onclick="donateSect()" ${disabled}>Đóng góp</button></div>
    <div id="sectDonationPreview" class="mode-info">Linh Thạch bậc 1: 100 → 1 EXP Tông Môn + 100 Linh Thạch Tông Môn + 1 Xu. Mỗi bậc tiền tệ cao hơn nhân thêm 10 lần.</div>`;
    const update = () => { const c = (r.currencies || []).find(x => String(x.vp_id) === String($('sectDonateCurrency')?.value)); const a = parseInt($('sectDonateAmount')?.value || 100); if (!c) return; const base = a / 100, m = c.multiplier; $('sectDonationPreview').innerHTML = `Đóng góp <b>${a.toLocaleString('vi-VN')} ${c.name}</b> → <b>+${Math.floor(base * m).toLocaleString('vi-VN')} EXP Tông Môn</b> · <b>+${Math.floor(a * m).toLocaleString('vi-VN')} Linh Thạch Tông Môn</b> · <b>+${Math.floor(base * m).toLocaleString('vi-VN')} Xu Tông Môn</b>.`; };
    $('sectDonateCurrency')?.addEventListener('change', update); $('sectDonateAmount')?.addEventListener('change', update); update();
}
function renderSectTreasure(r) {
    const box = $('sectTreasurePanel'); if (!box || !r.current) return;
    const itemOptions = (r.my_items || []).map(x => `<option value="${x.vp_key}">${x.ten || x.id_vp} x${x.so_luong || 1} · ${x.pham_cap_ten || ''} ${x.do_tinh_khiet_ten || ''}</option>`).join('');
    const warehouse = (r.warehouse || []).map(x => { const it = x.item || {}; return `<div class="sect-item-card"><b style="color:${it.do_tinh_khiet_mau || '#f4f4f4'}">${it.ten || 'Vật phẩm'}</b><small>${it.pham_cap_ten || ''} · ${it.do_tinh_khiet_ten || ''} · x${it.so_luong || 1}</small>${r.current.can_manage_treasure ? `<div class="sect-inline"><input id="tmQty_${x.kho_uid}" type="number" min="1" max="${it.so_luong || 1}" value="${it.so_luong || 1}"><input id="tmPrice_${x.kho_uid}" type="number" min="1" value="10" placeholder="Giá Xu"><button class="small gold" onclick="listSectTreasure('${x.kho_uid}')">Đưa lên Bảo Các</button></div>` : '<small>Đang chờ Trưởng lão / Phó tông chủ / Tông chủ định giá.</small>'}</div>` }).join('') || ttEmpty('Kho Tông Môn đang trống.', 'Thành viên có thể góp vật phẩm vào kho.');
    const shop = (r.treasure_shop || []).map(x => { const it = x.item || {}; return `<div class="sect-item-card"><b style="color:${it.do_tinh_khiet_mau || '#f4f4f4'}">${it.ten || 'Vật phẩm'}</b><small>${it.pham_cap_ten || ''} · ${it.do_tinh_khiet_ten || ''}</small><small>Còn ${x.so_luong} · ${Number(x.price).toLocaleString('vi-VN')} Xu / đơn vị</small><button class="small blue" onclick="buySectTreasure(${x.id})">Mua 1</button></div>` }).join('') || '<p class="muted">Bảo Các chưa có vật phẩm được định giá.</p>';
    box.innerHTML = `<h3 class="sub-title">🏪 Tông Môn Bảo Các</h3><div class="mode-info">Xu Tông Môn của bạn: <b>${Number(r.current.my_coins || 0).toLocaleString('vi-VN')}</b>. Vật phẩm góp trước tiên vào Kho Tông Môn; Trưởng lão, Phó tông chủ và Tông chủ có thể định giá và đưa lên Bảo Các.</div>
  <h4>Góp vật phẩm</h4><div class="sect-form-row"><select id="sectItemContribute">${itemOptions || '<option value="">Không có vật phẩm phù hợp</option>'}</select><input id="sectItemQty" type="number" min="1" value="1"><button class="gold" onclick="contributeSectItem()" ${itemOptions ? '' : 'disabled'}>Góp vào kho</button></div>
  <h4>Kho Tông Môn</h4><div class="sect-card-grid">${warehouse}</div><h4>Vật phẩm đang bán</h4><div class="sect-card-grid">${shop}</div>`;
}
function renderSectFormation(r) {
    const box = $('sectFormationPanel'); if (!box || !r.current) return; const f = r.current.formation || {};
    box.innerHTML = `<h3 class="sub-title">☯ Trận Pháp Tông Môn</h3><div class="mode-info">Cấp Tông Môn ${r.current.level} · hiệu quả hiện tại: <b>+${Number(f.bonus_percent || 0)}% EXP mỗi lần Tu luyện</b>.<br>Chi phí mỗi lần: <b>${Number(f.cost || 10000).toLocaleString('vi-VN')} Linh Thạch Tông Môn</b> · kéo dài thêm <b>${Math.round((f.duration || 1800) / 60)} phút</b>.<br>Kho hiện có: <b>${Number(r.current.treasury || 0).toLocaleString('vi-VN')}</b>.</div>
 <div class="formation-status ${f.active ? 'active' : ''}">${f.active ? `🟢 Đang vận hành · còn ${fmtSectTime(f.remaining)}` : '⚫ Chưa kích hoạt'}</div>${r.current.can_formation ? `<button class="purple" onclick="activateSectFormation()">${f.active ? 'Duy trì thêm 30 phút' : 'Kích hoạt Trận Pháp'}</button>` : '<button class="purple" disabled>Chỉ Tông chủ / Phó tông chủ được kích hoạt</button>'}<p class="muted">Chỉ Tông chủ và Phó tông chủ có thể dùng Linh Thạch Tông Môn trong kho để kích hoạt hoặc kéo dài Trận Pháp.</p>`;
}
async function loadSect() {
    if (!token) return;
    try {
        const r = await api('/api/sect'); sectData = r; ensureSectRealtime(r.current?.id || 0);
        if (r.current) {
            $('sectMembersSection')?.classList.remove('hidden');
            const next = r.current.next_exp ? ` / ${Number(r.current.next_exp).toLocaleString('vi-VN')} EXP` : '';
            $('sectCurrent').innerHTML = `<b>🏯 ${socialEsc(r.current.name)}</b> <span style="color:${socialEsc(r.current.grade_color)}">[${socialEsc(r.current.grade_name)}]</span><br>Tông chủ: ${socialEsc(r.current.owner)} · <b>Chức vụ của bạn: ${socialEsc(r.current.my_role_name)}</b> · Cấp ${r.current.level} · EXP ${Number(r.current.exp).toLocaleString('vi-VN')}${next}<br>Thành viên ${r.current.member_count}/${r.current.member_limit} · Linh Thạch Tông Môn: ${Number(r.current.treasury).toLocaleString('vi-VN')} · Xu của bạn: ${Number(r.current.my_coins).toLocaleString('vi-VN')}`;
            $('sectActions').innerHTML = `${r.current.can_manage ? `<label class="sect-approval-toggle"><input type="checkbox" ${r.current.require_approval ? 'checked' : ''} onchange="toggleSectApproval(this.checked)"> Gia nhập phải chờ xét duyệt</label>` : ''}${!r.current.is_owner ? '<button class="ghost" onclick="leaveSect()">Rời Tông Môn</button>' : ''}`;
            $('sectFeatureTabs').classList.remove('hidden'); renderSectDonate(r); renderSectTreasure(r); renderSectFormation(r); renderSectChatShell(); loadSectChat(); showSectFeature(sectFeature, document.querySelector(`#sectFeatureTabs button[onclick*="${sectFeature}"]`));
        } else {
            $('sectMembersSection')?.classList.add('hidden');
            const cd = Number(r.join_cooldown_remaining || 0); const cdText = cd > 0 ? `<br><b>⏳ Chờ gia nhập:</b> ${fmtSectTime(cd)}.` : ''; const pending = r.pending_application ? `<br>📨 Đang chờ <b>${socialEsc(r.pending_application.name)}</b> duyệt đơn.` : ''; $('sectCurrent').innerHTML = `<b>Bạn chưa gia nhập Tông Môn.</b><br>Lập Tông Môn mới cần ${r.create_fee.toLocaleString('vi-VN')} linh thạch.${cdText}${pending}`;
            $('sectActions').innerHTML = `<input id="sectName" maxlength="30" placeholder="Tên Tông Môn" ${Number(r.join_cooldown_remaining || 0) > 0 ? 'disabled' : ''}><button class="blue" onclick="createSect()" ${Number(r.join_cooldown_remaining || 0) > 0 ? 'disabled' : ''}>Khai sơn lập phái</button>`;
            $('sectFeatureTabs').classList.add('hidden');['sectDonatePanel', 'sectTreasurePanel', 'sectFormationPanel'].forEach(id => $(id)?.classList.add('hidden'));
        }
        document.getElementById('sectApplications')?.remove(); if (r.current?.can_approve && (r.applications || []).length) { $('sectMembers').insertAdjacentHTML('beforebegin', `<div id="sectApplications"><h3 class="sub-title">Đơn xin gia nhập</h3>${r.applications.map(a => `<div class="rank"><strong>📨</strong><div><b>${socialEsc(a.name)}</b><small>Đang chờ xét duyệt</small></div><div><button class="small blue" onclick="approveSectApplication(${a.id})">Duyệt</button> <button class="small red" onclick="rejectSectApplication(${a.id})">Từ chối</button></div></div>`).join('')}</div>`); } else { document.getElementById('sectApplications')?.remove(); }
        $('sectMembers').innerHTML = r.current ? (r.members.map((x, i) => {
            const isSelf = Number(x.user_id) === Number(r.current.my_user_id || 0), isOwner = Number(x.role) === 3;
            let actions = '';
            if (r.current.can_manage && !isSelf && !isOwner) {
                actions += `<select id="sectRole_${x.user_id}" class="small"><option value="0" ${x.role === 0 ? 'selected' : ''}>Thành viên</option><option value="1" ${x.role === 1 ? 'selected' : ''}>Trưởng lão</option><option value="2" ${x.role === 2 ? 'selected' : ''}>Phó tông chủ</option></select><button class="small blue" onclick="setSectMemberRole(${x.user_id})">Phong chức</button>`;
                if (r.current.is_owner) actions += `<button class="small purple" onclick="transferSectOwner(${x.user_id})">Truyền ngôi</button>`;
                actions += `<button class="small red" onclick="expelSectMember(${x.user_id})">Trục xuất</button>`;
            }
            return `<div class="rank sect-member-rank"><strong>${i + 1}</strong><div><b>${socialEsc(x.name)}</b><small>${x.role_name} · ${socialEsc(x.realm || 'Không rõ')} · EXP ${Number(x.exp || 0).toLocaleString('vi-VN')} · ${x.contribution.toLocaleString('vi-VN')} cống hiến</small></div><div class="sect-member-actions">${actions}</div></div>`;
        }).join('') || '<p class="muted">Chưa có thành viên.</p>') : '';
    } catch (e) { $('sectCurrent').textContent = e.message }
}
async function createSect() {
    const name = $('sectName')?.value.trim();
    if (!name) return toast('Hãy nhập tên Tông Môn', true);
    try {
        let r = await api('/api/sect/create', {
            method: 'POST',
            body: JSON.stringify({
                name
            })
        });
        player = r.player;
        renderPlayer();
        toast(r.message);
        loadSect()
    } catch (e) {
        toast(e.message, true)
    }
}
async function toggleSectApproval(enabled) { try { const r = await api('/api/sect/approval/toggle', { method: 'POST', body: JSON.stringify({ enabled }) }); toast(r.message); loadSect() } catch (e) { toast(e.message, true); loadSect() } }
async function approveSectApplication(application_id) { try { const r = await api('/api/sect/application/approve', { method: 'POST', body: JSON.stringify({ application_id }) }); toast(r.message); loadSect() } catch (e) { toast(e.message, true) } }
async function rejectSectApplication(application_id) { try { const r = await api('/api/sect/application/reject', { method: 'POST', body: JSON.stringify({ application_id }) }); toast(r.message); loadSect() } catch (e) { toast(e.message, true) } }
async function setSectMemberRole(target_id) { const role = parseInt($(`sectRole_${target_id}`)?.value || 0); try { const r = await api('/api/sect/member/role', { method: 'POST', body: JSON.stringify({ target_id, role }) }); toast(r.message); loadSect() } catch (e) { toast(e.message, true) } }
async function transferSectOwner(target_id) { const name = (sectData?.members || []).find(x => Number(x.user_id) === Number(target_id))?.name || 'người này'; if (!(await ttConfirm({title:'Truyền ngôi Tông chủ', message:`Truyền ngôi Tông chủ cho ${name}? Sau khi truyền ngôi bạn sẽ trở thành Phó tông chủ.`, confirmText:'Truyền ngôi', danger:true, hold:true}))) return; try { const r = await api('/api/sect/member/transfer-owner', { method: 'POST', body: JSON.stringify({ target_id }) }); toast(r.message); loadSect() } catch (e) { toast(e.message, true) } }
async function expelSectMember(target_id) { const name = (sectData?.members || []).find(x => Number(x.user_id) === Number(target_id))?.name || 'người này'; if (!(await ttConfirm({title:'Trục xuất thành viên', message:`Trục xuất ${name} khỏi Tông Môn? Người này sẽ phải chờ 24 giờ mới được gia nhập Tông Môn khác.`, confirmText:'Trục xuất', danger:true, hold:true}))) return; try { const r = await api('/api/sect/member/expel', { method: 'POST', body: JSON.stringify({ target_id }) }); toast(r.message); loadSect() } catch (e) { toast(e.message, true) } }
async function joinSect(sect_id) {
    try {
        let r = await api('/api/sect/join', {
            method: 'POST',
            body: JSON.stringify({
                sect_id
            })
        });
        toast(r.message);
        loadSect()
    } catch (e) {
        toast(e.message, true)
    }
}
async function leaveSect() {
    try {
        let r = await api('/api/sect/leave', {
            method: 'POST'
        });
        toast(r.message);
        loadSect()
    } catch (e) {
        toast(e.message, true)
    }
}
async function donateSect() {
    const vp_id = parseInt($('sectDonateCurrency')?.value || 0), amount = parseInt($('sectDonateAmount')?.value || 0);
    try { const r = await api('/api/sect/donate', { method: 'POST', body: JSON.stringify({ vp_id, amount }) }); toast(r.message); await refresh(); await loadSect() } catch (e) { toast(e.message, true) }
}
async function activateSectFormation() { try { const r = await api('/api/sect/formation/activate', { method: 'POST' }); toast(r.message); await loadSect() } catch (e) { toast(e.message, true) } }
async function contributeSectItem() { const vp_key = $('sectItemContribute')?.value, quantity = parseInt($('sectItemQty')?.value || 1); if (!vp_key) return toast('Không có vật phẩm để góp', true); try { const r = await api('/api/sect/treasure/contribute', { method: 'POST', body: JSON.stringify({ vp_key, quantity }) }); toast(r.message); await refresh(); await loadSect() } catch (e) { toast(e.message, true) } }
async function listSectTreasure(uid) { const quantity = parseInt($(`tmQty_${uid}`)?.value || 1), price = parseInt($(`tmPrice_${uid}`)?.value || 0); if (price < 1) return toast('Giá phải lớn hơn 0 Xu', true); try { const r = await api('/api/sect/treasure/list', { method: 'POST', body: JSON.stringify({ kho_uid: uid, quantity, price }) }); toast(r.message); await loadSect() } catch (e) { toast(e.message, true) } }
async function buySectTreasure(id) { try { const r = await api('/api/sect/treasure/buy', { method: 'POST', body: JSON.stringify({ listing_id: id, quantity: 1 }) }); toast(r.message); if (r.player) { player = r.player; renderPlayer() } await loadSect() } catch (e) { toast(e.message, true) } }



// ===== Chiến đấu theo lượt + chỉ số mở rộng =====
function renderPlayer() {
    if (!player) return;
    $('name').textContent = player.ten;
    if ($('profileTitle')) $('profileTitle').textContent = player.isvip ? 'Hồ sơ nhân vật - Khí Vận Chi Tử' : 'Hồ sơ nhân vật';
    renderVipCountdown();
    const heroTitle = $('heroTitle');
    if (heroTitle) {
        const t = player.danh_hieu;
        heroTitle.classList.toggle('hidden', !t);
        heroTitle.textContent = t ? `${t.icon || '✦'} ${t.ten}` : '';
        heroTitle.style.setProperty('--title-color', t?.mau || '#e8ca8e');
    }
    $('battlePlayer').textContent = player.ten;
    $('realm').textContent = player.canh_gioi;
    $('realm2').textContent = player.canh_gioi;
    $('realmShort').textContent = player.canh_gioi;
    $('cultivation').textContent = player.tu_vi.toLocaleString('vi-VN');
    if ($('stones')) $('stones').textContent = 'Xem tất cả';
    $('atk').textContent = player.atk;
    $('def').textContent = player.def;
    $('hp').textContent = `${player.hp} / ${player.hp_max}`;
    $('hpTop').textContent = `${player.hp}/${player.hp_max}`;
    $('battlePlayerHp').textContent = `HP ${player.hp}/${player.hp_max} · Nội năng ${player.noi_nang}/${player.noi_nang_max}`;
    if ($('energy')) $('energy').textContent = `${player.noi_nang} / ${player.noi_nang_max}`;
    if ($('speed')) $('speed').textContent = player.toc_do;
    if ($('critRate')) $('critRate').textContent = `${Math.round(player.ti_le_bao_kich * 100)}%`;
    if ($('critDamage')) $('critDamage').textContent = `${Math.round(player.sat_thuong_bao_kich * 100)}%`;
    if ($('luck')) $('luck').textContent = player.may_man;
    if ($('linhCan')) {
        const lcRows = Array.isArray(player.linh_can_chi_tiet) ? player.linh_can_chi_tiet : [];
        const heMap = { kim:'Kim', moc:'Mộc', thuy:'Thủy', hoa:'Hỏa', tho:'Thổ' };
        const shortNames = lcRows.map(x => heMap[String(x.he || '').toLowerCase()] || String(x.he || '')).filter(Boolean);
        $('linhCan').textContent = player.linh_can_da_thuc_tinh
            ? `Linh căn: ${shortNames.length ? shortNames.join(' · ') : 'Đã thức tỉnh'}`
            : 'Linh căn: Chưa thức tỉnh';
        $('linhCan').classList.toggle('is-awakened', !!player.linh_can_da_thuc_tinh);
        $('linhCan').setAttribute('aria-disabled', player.linh_can_da_thuc_tinh ? 'false' : 'true');
    }
    if ($('awakenLinhCan')) $('awakenLinhCan').classList.toggle('hidden', !!player.linh_can_da_thuc_tinh);
    if ($('theChat')) {
        const tc = player.the_chat_chi_tiet;
        $('theChat').textContent = tc ? `Thể chất: ${tc.ten} · ${tc.ten_pham_chat}` : 'Thể chất: Chưa thức tỉnh';
        $('theChat').classList.toggle('is-awakened', !!tc);
        $('theChat').setAttribute('aria-disabled', tc ? 'false' : 'true');
    }
    if ($('awakenTheChat')) $('awakenTheChat').classList.toggle('hidden', !!player.the_chat_da_thuc_tinh);
    syncHeroTraitsDisplay();
    $('progress').style.width = player.progress + '%';
    $('progressText').textContent = `${player.tu_vi.toLocaleString('vi-VN')} / ${player.tu_vi_can.toLocaleString('vi-VN')}`;
    $('cultivateCd').textContent = player.cultivate_cd ? `Còn ${player.cultivate_cd} giây hồi tu luyện.` : 'Linh khí đã đầy, có thể tu luyện.';

    const heroCharacter = document.getElementById('heroCharacter');

    if (heroCharacter && player) {
        const gender = Number(player.gioi_tinh ?? player.gender ?? 0);

        heroCharacter.classList.remove('male', 'female');

        if (gender === 1) {
            heroCharacter.classList.add('female');
        } else {
            heroCharacter.classList.add('male');
        }
    }

    // Đồng bộ toàn bộ chibi chiến đấu/trang bị theo giới tính player.
    syncPlayerBattleChibis();
}
let __combatLocked = false;
let __vipAutoCombat = false;
let __vipAutoCombatBusy = false;

function renderCombatSkillEffects(effects){
    const box=$('combatSkillEffects');if(!box)return;const rows=Array.isArray(effects)?effects:[];
    if(!rows.length){box.classList.add('hidden');box.innerHTML='';return}
    box.classList.remove('hidden');box.innerHTML='<b>🜂 Hiệu ứng kỹ năng trên mục tiêu</b><div>'+rows.map(x=>`<span class="v68-effect-chip ${socialEsc(x.loai||'debuff')}">${socialEsc(x.ten||x.effect_key)}${Number(x.stacks||1)>1?` ×${Number(x.stacks)}`:''} · ${Number(x.turns||0)} lượt</span>`).join('')+'</div>';
}
function renderBattle(b) {
    const active = !!(b && b.active);
    __combatLocked = active;
    document.body.classList.toggle('combat-locked', active);
    $('startFightBtn').classList.toggle('hidden', active);
    $('combatActions').classList.toggle('hidden', !active);
    if (active) {
        $('monsterName').textContent = b.monster.ten;
        $('monsterHp').textContent = `HP ${b.monster.hp}/${b.monster.hp_max} · Tốc ${b.monster.speed}`;
        $('battlePlayerHp').textContent = `HP ${b.player_hp}/${player.hp_max} · Nội năng ${player.noi_nang}/${player.noi_nang_max}`
    } else {
        $('monsterName').textContent = 'Chưa có đối thủ';
        $('monsterHp').textContent = 'HP ?';
        __vipAutoCombat = false;
    }
    syncVipAutoFightButton();
}
async function loadCombatState() {
    try {
        const r = await api('/api/combat/state');
        player = r.player;
        renderPlayer();
        renderBattle(r.battle);
        renderCombatSkillEffects(r.effects || []);
        if (r.battle?.active) {
            __oldOpenPage('fight');
            $('combatLog').textContent = $('combatLog').textContent || 'Trận chiến đang tiếp diễn. Hãy chọn hành động.'
        }
    } catch (e) { }
}
function applyCombatResponse(r) {
    player = r.player;
    renderPlayer();
    const actionLines = Array.isArray(r.log) ? r.log.filter(Boolean) : [];
    renderBattle(r.battle);
    if (Array.isArray(r.effects)) renderCombatSkillEffects(r.effects);
    else if (!r.battle?.active) renderCombatSkillEffects([]);
    const logEl = $('combatLog');
    const savedLines = Array.isArray(r.battle?.logs) ? r.battle.logs.filter(Boolean) : [];
    const lines = savedLines.length ? savedLines : actionLines;
    if (logEl && lines.length) logEl.textContent = lines.join('\n');
    if (r.result?.ended) {
        showPveResult(r.result);
        loadInventory();
        // V94.1: cập nhật ngay 4 ô Lịch Luyện sau khi quái bị hạ.
        // Backend đã đặt respawn_at 60 giây; frontend chỉ cần lấy lại payload mới.
        refreshLichLuyenAfterCombat();
    }
    else if (actionLines.length) toast(actionLines.join('  '), false, { combat: true });
}
async function combatNormal() {
    if (__vipAutoCombat) return null;
    try {
        playSwordSwing('pvePlayerChibi');
        const r = await api('/api/combat/normal', { method: 'POST' });
        applyCombatResponse(r);
        return r;
    } catch (e) {
        toast(e.message, true);
        return null;
    }
}

function syncVipAutoFightButton() {
    const btn = $('vipAutoFightBtn');
    if (!btn) return;
    const allowed = !!(player && player.isvip && __combatLocked);
    btn.classList.toggle('hidden', !allowed);
    btn.textContent = __vipAutoCombat ? '⏹ Dừng tự động' : '⚡ Tự động đánh (VIP)';
}

function stopVipAutoCombat() {
    __vipAutoCombat = false;
    syncVipAutoFightButton();
}

async function toggleVipAutoCombat() {
    if (!(player && player.isvip)) return toast('Tự động đánh là đặc quyền VIP.', true);
    if (!__combatLocked) return toast('Chưa có trận chiến đang diễn ra.', true);
    if (__vipAutoCombat) { stopVipAutoCombat(); return; }
    if (__vipAutoCombatBusy) return;
    __vipAutoCombat = true; __vipAutoCombatBusy = true; syncVipAutoFightButton();
    try {
        while (__vipAutoCombat && __combatLocked) {
            playSwordSwing('pvePlayerChibi');
            let r;
            try { r = await api('/api/combat/auto-normal', { method: 'POST' }); }
            catch (e) { toast(e.message, true); break; }
            applyCombatResponse(r);
            if (r?.result?.ended || !r?.battle?.active) break;
            await new Promise(resolve => setTimeout(resolve, 350));
        }
    } finally {
        __vipAutoCombat = false; __vipAutoCombatBusy = false; syncVipAutoFightButton();
    }
}

function closeCombatPicker() {
    const el = $('combatPicker');
    if (el) el.classList.add('hidden')
}
async function openSkillPicker() {
    try {
        const r = await api('/api/combat/skills');
        $('pickerTitle').textContent = 'Kỹ năng đã học';
        $('pickerGrid').innerHTML = r.skills.length ? r.skills.map(s => `<div class="item skill-combat-card ${s.cooldown_left > 0 ? 'skill-cooldown' : ''}"><div class="skill-cd-badge ${s.cooldown_left > 0 ? '' : 'hidden'}">${s.cooldown_left}</div><h4>${s.ten}</h4><div class="combat-skill-meta">Loại ${s.kha_nang} · ${s.chi_so} × ${s.thong_so}<br>⚡ ${s.noinang} nội năng · ⏳ ${s.cooldown_left ? s.cooldown_left + ' lượt hồi còn lại' : s.hoi_chieu + ' lượt hồi chiêu'}</div><footer><span>${s.cooldown_left > 0 ? 'Đang hồi chiêu' : s.usable ? 'Sẵn sàng' : 'Chưa thể dùng'}</span><button class="purple small" ${s.usable ? '' : 'disabled'} onclick="combatSkill('${s.key}')">Dùng</button></footer></div>`).join('') : '<p class="muted">Bạn chưa có kỹ năng chủ động nào đã học trong DB.</p>';
        $('combatPicker').classList.remove('hidden')
    } catch (e) {
        toast(e.message, true)
    }
}
async function combatSkill(key) {
    try {
        closeCombatPicker();
        const r = await api('/api/combat/skill', {
            method: 'POST',
            body: JSON.stringify({ key })
        });
        // Chỉ phát animation khi backend đã thật sự thi triển kỹ năng thành công.
        playBattleChibi('pvePlayerChibi', 'skill', 700);
        applyCombatResponse(r);
    } catch (e) {
        toast('Không thể thi triển kỹ năng: ' + e.message, true)
    }
}
async function openCombatBag() {
    try {
        const r = await api('/api/combat/items');
        $('pickerTitle').textContent = 'Nhẫn Không Gian';
        $('pickerGrid').innerHTML = r.items.length ? r.items.map(i => `<div class="item"><div class="icon">🧪</div><h4>${i.ten}</h4><p>x${i.qty} · Dùng vật phẩm sẽ tiêu hao 1 lượt.</p><footer><span>${i.pham_cap_ten || ''}</span><button class="blue small" onclick="combatItem(${i.id})">Sử dụng</button></footer></div>`).join('') : '<p class="muted">Không có vật phẩm tiêu hao có thể dùng.</p>';
        $('combatPicker').classList.remove('hidden')
    } catch (e) {
        toast(e.message, true)
    }
}
async function combatItem(item_id) {
    try {
        closeCombatPicker();
        applyCombatResponse(await api('/api/combat/item', {
            method: 'POST',
            body: JSON.stringify({
                item_id
            })
        }));
        loadInventory()
    } catch (e) {
        toast(e.message, true)
    }
}
async function combatFlee() {
    try {
        const r = await api('/api/combat/flee', {
            method: 'POST'
        });
        applyCombatResponse(r);
        if (!r.log?.length) toast('Đã thử chạy trốn', !r.escaped)
    } catch (e) {
        toast(e.message, true)
    }
}
const __oldOpenPage = openPage;
openPage = function (name) {
    if (__combatLocked && name !== 'fight') {
        toast('Đang Lịch Luyện. Hãy hạ yêu thú hoặc chạy trốn thành công trước.', true);
        return
    }
    __oldOpenPage(name);
    if (name === 'fight') {
        loadCombatState();
        // Tải lại cây bản đồ + map đã xem gần nhất để refresh trang vẫn ở đúng Lịch Luyện.
        // Nếu chưa từng chọn map thì mở map mà nhân vật đang đứng.
        if (!__combatLocked) restoreLichLuyenView();
    }
}

// ===== Tu luyện/Cảnh giới data-driven =====
function cultivationButtons(c) {
    if (!c) return '';
    if (c.retreat?.active) return '<button class="ghost" disabled>🌙 Đang Bế Quan</button>';
    if (c.action === 'cultivate') return `<div class="cultivate-inline-row" style="display:flex;align-items:center;gap:10px;flex-wrap:wrap"><button class="gold cultivate-action-btn" onclick="doCultivate()" ${c.cooldown ? 'disabled' : ''}>🧘 Tu luyện</button><span class="cultivate-inline-countdown muted" data-cultivate-countdown></span></div>`;
    if (c.action === 'stage_up') return '<button class="blue" onclick="doStageUp()">⬆️ Thăng tầng</button>';
    if (c.action === 'breakthrough') {
        if (!c.can_breakthrough) {
            const reason = c.breakthrough_block_reason || `Cần 100 Cơ Duyên (${c.fate}/100)`;
            return `<button class="ghost" disabled title="${alchemyEsc(reason)}">🔒 ${alchemyEsc(reason)}</button>`;
        }
        return '<button class="blue" onclick="doBreakthrough()">⚡ Đột Phá</button><button class="purple" onclick="doTribulation()">🌩️ Độ Kiếp</button>';
    }
    return '<button class="ghost" disabled>👑 Đã đạt cảnh giới tối đa</button>';
}
const __renderPlayerCult = renderPlayer;
renderPlayer = function () {
    __renderPlayerCult();
    if (!player?.cultivation) return;
    const c = player.cultivation;
    $('realm').textContent = c.display_name;
    $('realm2').textContent = c.display_name;
    $('realmShort').textContent = c.display_name;
    $('cultivation').textContent = Number(c.exp).toLocaleString('vi-VN');
    $('progressText').textContent = `${Number(c.exp).toLocaleString('vi-VN')} / ${Number(c.required_exp).toLocaleString('vi-VN')}`;
    $('progress').style.width = Math.min(100, c.exp / Math.max(1, c.required_exp) * 100) + '%';
    if ($('fateText')) {
        const b=c.cultivation_exp_bonus||{}, total=Number(b.total_percent||0), best=b.linh_can_best||null, parts=[];
        const lc=Number(b.linh_can_percent||0); parts.push(`Linh Căn ${lc>=0?'+':''}${lc.toFixed(1)}%${best?` (tốt nhất: ${best.he||''} ${best.do_tinh_khiet||0}% · ${best.pham_chat_ten||''})`:''}`);
        for(const [k,n] of [['equipment_percent','Trang bị'],['server_percent','Server'],['vip_percent','VIP'],['dao_lu_percent','Đạo Lữ'],['event_percent','Sự Kiện'],['tong_mon_percent','Tông Môn'],['pill_percent','Linh Đan'],['demon_percent','Nhập Ma']]){const v=Number(b[k]||0);if(Math.abs(v)>0.0001)parts.push(`${n} ${v>=0?'+':''}${v.toFixed(1)}%`)}
        $('fateText').textContent = `🍀 Cơ Duyên: ${c.fate}/100${c.is_demonized ? ' · 😈 Nhập Ma' : ''} · Tu luyện bonus: ${total>=0?'+':''}${total.toFixed(1)}% · ${parts.join(' · ')} · Độ Kiếp bonus: +${Math.round(c.tribulation_bonus * 100)}%`;
    }
    const buttons = cultivationButtons(c);
    if ($('cultivationActions')) $('cultivationActions').innerHTML = buttons;
    if ($('cultivationActionsPage')) $('cultivationActionsPage').innerHTML = buttons;
    renderCultivateCountdown();
    if ($('cultivateCd')) {
        renderCultivateCountdown();
    }
    if ($('retreatInfo')) {
        const homeExp=Number(c.dong_phu_retreat_exp_bonus_percent||0);
        $('retreatInfo').textContent = c.retreat?.active ? `🌙 Bế Quan còn ${Math.ceil(c.retreat.remaining / 60)} phút. Trong thời gian này mọi hoạt động gameplay bị khóa.` : ('Bế Quan từ 4 đến 8 giờ. Từ 90% thời gian trở lên có thể Xuất Quan mà không chịu phạt sớm.' + (homeExp>0?` · Dạ Linh Châu +${homeExp}% EXP Bế Quan.`:''));
    }
    const rl = $('retreatLock'),
        rt = $('retreatLockText');
    if (rl) {
        rl.classList.toggle('hidden', !c.retreat?.active);
        document.body.classList.toggle('battle-modal-open', !!c.retreat?.active)
    }
    if (rt && c.retreat?.active) {
        const pct = Math.min(100, Math.floor((c.retreat.elapsed / Math.max(1, c.retreat.duration)) * 100));
        rt.textContent = `Đã Bế Quan ${pct}% · Còn ${Math.ceil(c.retreat.remaining / 60)} phút.`
    }
}
async function doStageUp() {
    try {
        let r = await api('/api/cultivation/stage-up', {
            method: 'POST'
        });
        player = r.player;
        renderPlayer();
        toast((r.title ? r.title + ': ' : '') + r.message, !r.ok)
    } catch (e) {
        toast(e.message, true)
    }
}
async function doTribulation() {
    try {
        let r = await api('/api/cultivation/tribulation', {
            method: 'POST'
        });
        player = r.player;
        renderPlayer();
        if (r.dao_tam_status) renderDaoTamStatus(r.dao_tam_status);
        if (r.needs_tam_ma || r.needs_thien_kiep) { openDaoTamCenter(false); toast((r.title ? r.title + ': ' : '') + r.message, false); return; }
        toast((r.title ? r.title + ': ' : '') + r.message, !r.ok)
    } catch (e) {
        toast(e.message, true)
    }
}
async function startRetreat() {
    try {
        const minutes = parseInt($('retreatMinutes').value);
        let r = await api('/api/cultivation/retreat', {
            method: 'POST',
            body: JSON.stringify({
                minutes
            })
        });
        player = r.player;
        renderPlayer();
        toast(r.message, !r.ok)
    } catch (e) {
        toast(e.message, true)
    }
}
async function claimRetreat() {
    try {
        let r = await api('/api/cultivation/retreat/claim', {
            method: 'POST'
        });
        player = r.player;
        renderPlayer();
        toast(r.message, !r.ok)
    } catch (e) {
        toast(e.message, true)
    }
}


// ===== Lịch Luyện / Di chuyển data-driven =====
let __mapData = null;
let __openMapId = null;

function realmRange(x) {
    return `Cảnh giới ${x.canh_gioi_thap_nhat}${x.canh_gioi_cao_nhat ? ' → ' + x.canh_gioi_cao_nhat : '+'}`
}
function lichLuyenAllMaps() {
    if (!__mapData?.the_gioi) return [];
    const out = [];
    for (const w of __mapData.the_gioi) {
        out.push(...(w.ban_do || []));
        for (const k of (w.khu_vuc || [])) out.push(...(k.ban_do || []));
    }
    return out;
}
function lichLuyenCurrentMapId() {
    const m = lichLuyenAllMaps().find(x => !!x.dang_o_day);
    return Number(m?.id || 0);
}
function lichLuyenKnownMapId(id) {
    const n = Number(id || 0);
    return lichLuyenAllMaps().some(x => Number(x.id) === n) ? n : 0;
}
async function restoreLichLuyenView() {
    if (!token) return;
    await loadLichLuyen();
    const currentId = lichLuyenCurrentMapId();
    const wanted = lichLuyenKnownMapId(__openMapId) || lichLuyenKnownMapId(savedOpenMap()) || currentId;
    if (wanted) await showMap(wanted, true);
}
async function refreshLichLuyenAfterCombat() {
    if (!token) return;
    try {
        await loadLichLuyen();
        // Sau khi trận kết thúc, ưu tiên map người chơi thực sự đang đứng.
        // Nhờ vậy ô quái vừa chết hiện trạng thái hồi sinh ngay, không cần F5.
        const currentId = lichLuyenCurrentMapId() || lichLuyenKnownMapId(__openMapId) || lichLuyenKnownMapId(savedOpenMap());
        if (currentId) await showMap(currentId, true);
    } catch (e) {
        // Không làm gián đoạn màn hình kết quả nếu request đồng bộ map thất bại tạm thời.
    }
}
function mapButton(m) {
    const icon = Number(m.loai_map) === 0 ? ICON_CITY : ICON_SWORD;
    return `<button class="${m.dang_o_day ? 'gold' : m.du_canh_gioi ? 'blue' : 'ghost'} small" onclick="showMap(${m.id})">${m.dang_o_day ? '📍 ' : m.du_canh_gioi ? '' : '🔒 '}${icon} ${m.ten}</button>`
}
async function thucTinhLinhCan() {
    try {
        const r = await api('/api/linh-can/thuc-tinh', {
            method: 'POST'
        });
        player = r.player;
        renderPlayer();
        toast(r.message)
    } catch (e) {
        toast(e.message, true)
    }
}


const THE_CHAT_EFFECT_LABELS = {
    hp_percent: 'Khí huyết tối đa',
    atk_percent: 'Chiến lực',
    def_percent: 'Phòng ngự',
    noi_nang_percent: 'Nội năng tối đa',
    speed_percent: 'Thân pháp',
    crit_rate_percent: 'Tỷ lệ bạo kích',
    crit_damage_percent: 'Sát thương bạo kích',
    luck_flat: 'Khí vận',
    cultivation_exp_percent: 'EXP tu luyện'
};

function theChatEffectText(key, value) {
    const label = THE_CHAT_EFFECT_LABELS[key] || key;
    const n = Number(value || 0);
    const flat = key === 'luck_flat';
    const amount = `${n > 0 ? '+' : ''}${Number.isInteger(n) ? n : n.toFixed(2)}${flat ? '' : '%'}`;
    return { label, amount, positive: n >= 0 };
}

function linhCanHeLabel(he) {
    return ({ kim:'Kim', moc:'Mộc', thuy:'Thủy', hoa:'Hỏa', tho:'Thổ' })[String(he || '').toLowerCase()] || String(he || 'Không rõ');
}

function openLinhCanDetail() {
    if (!player?.linh_can_da_thuc_tinh) return;
    const rows = Array.isArray(player?.linh_can_chi_tiet) ? player.linh_can_chi_tiet : [];
    const body = $('linhCanDetailBody');
    if (!body) return;
    const cards = rows.map(x => `
        <div class="linh-can-element-card">
            <div>
                <b>${socialEsc(linhCanHeLabel(x.he))}</b>
                <small>${socialEsc(x.pham_chat_ten || 'Không rõ phẩm')}</small>
            </div>
            <strong>${Number(x.do_tinh_khiet || 0)}%</strong>
        </div>`).join('');
    body.innerHTML = `
        <div class="linh-can-detail-summary">
            <b>${rows.length} Linh Căn</b>
            <span>Tốc độ tu luyện hiện tại: <strong>${Number(player?.linh_can_he_so_exp || 100)}%</strong></span>
        </div>
        <div class="linh-can-elements">${cards || '<p class="muted">Chưa có dữ liệu chi tiết Linh Căn.</p>'}</div>
        <p class="muted linh-can-note">Phẩm và độ tinh khiết của từng Linh Căn ảnh hưởng đến hiệu quả tu luyện theo cấu hình hiện tại.</p>
        <div id="linhCanImprove" class="linh-can-improve"><p class="muted">Đang tải cách cải thiện Linh Căn…</p></div>`;
    $('linhCanDetailModal')?.classList.remove('hidden');
    document.body.classList.add('linh-can-modal-open');
    loadLinhCanImprove();
}

// V120: cải thiện Linh Căn (nâng phẩm Hạ -> Trung -> Thượng, đổi hệ).
async function loadLinhCanImprove() {
    const box = $('linhCanImprove');
    if (!box) return;
    try { renderLinhCanImprove(await api('/api/linh-can/cai-thien')); }
    catch (e) { box.innerHTML = `<p class="muted">${socialEsc(e.message)}</p>`; }
}
function renderLinhCanImprove(d) {
    const box = $('linhCanImprove');
    if (!box) return;
    const lt = Number(d?.linh_thach || 0), fmt = n => Number(n || 0).toLocaleString('vi-VN');
    const rows = (d?.linh_can || []).map(x => {
        const up = x.nang_cap, ch = x.doi_he;
        const vp = up?.vat_pham, thieu = vp && Number(vp.co) < 1;
        const upBtn = up ? `<button class="gold small" ${lt >= up.gia && !thieu ? '' : 'disabled'} onclick="linhCanUpgrade(${x.slot})">Nâng phẩm · ${fmt(up.gia)} LT</button>${vp ? `<small class="${thieu ? 'cho-den-bad' : 'muted'}">Cần 1 ${socialEsc(vp.ten)} (có ${Number(vp.co)})</small>` : ''}` : '<span class="muted">Đã đạt Cực phẩm</span>';
        const chBtn = ch ? `<button class="blue small" ${lt >= ch.gia ? '' : 'disabled'} onclick="linhCanChange(${x.slot})">Đổi hệ ngẫu nhiên · ${fmt(ch.gia)} LT</button>` : '';
        return `<div class="linh-can-improve-row"><b>${socialEsc(x.he_ten)} · ${socialEsc(x.pham_chat_ten)} (${Number(x.do_tinh_khiet)}%)</b><div class="actions">${upBtn}${chBtn}</div></div>`;
    }).join('');
    box.innerHTML = `<div class="the-chat-subsection-title">✦ Cải thiện Linh Căn</div>
        <p class="muted">Nâng phẩm đưa Linh Căn lên đầu phẩm kế tiếp (tối đa Cực phẩm) và cần thêm 1 Linh Căn Tinh đúng hệ, đúng bậc hiện tại (rơi 0.2% từ quái Thủ Lĩnh). Đổi hệ sẽ RANDOM sang một hệ bạn chưa có, giữ nguyên độ tinh khiết; kỹ năng yêu cầu hệ cũ có thể không dùng được nữa. Phí tính theo Linh Thạch, trả được bằng mọi loại tiền (quy đổi như shop). Tổng tài sản: ${fmt(lt)} Linh Thạch.</p>${rows}`;
}
async function linhCanUpgrade(slot) {
    if (!confirm('Nâng phẩm Linh Căn này?')) return;
    try {
        const r = await api('/api/linh-can/nang-cap', { method: 'POST', body: JSON.stringify({ slot }) });
        toast(r.message); if (r.player) { player = r.player; renderPlayer(); }
        openLinhCanDetail();
    } catch (e) { toast(e.message, true); }
}
async function linhCanChange(slot) {
    if (!confirm('Đổi hệ Linh Căn này sang một hệ NGẪU NHIÊN (không chọn được)? Kỹ năng yêu cầu hệ cũ có thể không dùng được nữa.')) return;
    try {
        const r = await api('/api/linh-can/doi-he', { method: 'POST', body: JSON.stringify({ slot }) });
        toast(r.message); if (r.player) { player = r.player; renderPlayer(); }
        openLinhCanDetail();
    } catch (e) { toast(e.message, true); }
}
window.linhCanUpgrade = linhCanUpgrade; window.linhCanChange = linhCanChange;

function closeLinhCanDetail() {
    $('linhCanDetailModal')?.classList.add('hidden');
    document.body.classList.remove('linh-can-modal-open');
}

function renderTheChatEffectGrid(tc) {
    const effects = Object.entries(tc?.hieu_ung || {}).filter(([, v]) => Number(v) !== 0);
    // V120: Thể Chất Thượng phẩm có thêm một nội tại chiến đấu riêng.
    const special = (tc?.dac_thu && !String(tc.mo_ta || '').includes(tc.dac_thu.mo_ta)) ? `<div class="the-chat-special"><b>✦ Nội tại: ${socialEsc(tc.dac_thu.ten)}</b><span>${socialEsc(tc.dac_thu.mo_ta)}</span></div>` : '';
    return `${special}<div class="the-chat-effects">${effects.length ? effects.map(([key, value]) => {
        const e = theChatEffectText(key, value);
        return `<div class="the-chat-effect ${e.positive ? 'buff' : 'debuff'}"><span>${socialEsc(e.label)}</span><b>${socialEsc(e.amount)}</b></div>`;
    }).join('') : '<div class="mode-info">Thể Chất này chưa có hiệu ứng được cấu hình.</div>'}</div>`;
}

function renderTheChatOwnedAccordion(x, active) {
    const status = active ? 'Đang sử dụng' : 'Đã sở hữu';
    return `<details class="the-chat-body-accordion ${active ? 'active' : ''}" ${active ? 'open' : ''}>
        <summary>
            <span class="the-chat-accordion-main">
                <b>${socialEsc(x.ten || 'Thể Chất')}</b>
                <small>${socialEsc(x.ten_pham_chat || '')}</small>
            </span>
            <span class="the-chat-accordion-status">${status}</span>
        </summary>
        <div class="the-chat-accordion-content">
            ${x.mo_ta ? `<p class="the-chat-description">${socialEsc(x.mo_ta)}</p>` : ''}
            ${renderTheChatEffectGrid(x)}
            <div class="actions">
                ${active
                    ? '<button class="ghost" disabled>✓ Đang sử dụng</button>'
                    : `<button class="blue" onclick="switchTheChat(${Number(x.id)})">↻ Chuyển sang Thể Chất này</button>`}
            </div>
        </div>
    </details>`;
}

function renderTheChatEvolutionAccordion(x) {
    const t = x.target || {};
    const checks = Array.isArray(x.conditions) ? x.conditions : [];
    const checkHtml = checks.map(c => `<div class="the-chat-condition ${c.ok ? 'ok' : 'missing'}"><span>${c.ok ? '✓' : '✕'} ${socialEsc(c.label || '')}</span>${c.type === 'item' ? `<small>Đang có ${Number(c.current || 0)}/${Number(c.need || 0)}</small>` : c.current ? `<small>Hiện tại: ${socialEsc(String(c.current))}</small>` : ''}</div>`).join('');
    let action = '';
    if (x.already_owned) {
        action = `<button class="blue" onclick="switchTheChat(${Number(t.id)})">Đã sở hữu · Chuyển sang</button>`;
    } else {
        action = `<button class="gold" ${x.can_evolve ? '' : 'disabled'} onclick="evolveTheChat(${Number(t.id)},'${socialEsc(String(t.ten || '')).replace(/'/g, '&#39;')}')">☯ Tiến hóa thành ${socialEsc(t.ten || '')}</button>`;
    }
    const stateText = x.already_owned ? 'Đã sở hữu' : (x.can_evolve ? 'Đủ điều kiện' : 'Chưa mở khóa');
    return `<details class="the-chat-body-accordion evolution ${x.can_evolve ? 'ready' : ''}">
        <summary>
            <span class="the-chat-accordion-main">
                <b>${socialEsc(t.ten || 'Thể Chất')}</b>
                <small>${socialEsc(t.ten_pham_chat || '')}</small>
            </span>
            <span class="the-chat-accordion-status">${stateText}</span>
        </summary>
        <div class="the-chat-accordion-content">
            ${t.mo_ta ? `<p class="the-chat-description">${socialEsc(t.mo_ta)}</p>` : ''}
            ${renderTheChatEffectGrid(t)}
            <div class="the-chat-subsection-title">📜 Điều kiện mở khóa</div>
            <div class="the-chat-condition-list">${checkHtml || '<div class="mode-info">Nhánh này chưa có điều kiện được cấu hình.</div>'}</div>
            ${x.guide ? `<div class="the-chat-evolution-guide-text"><b>Hướng dẫn:</b> ${socialEsc(x.guide)}</div>` : ''}
            <div class="actions">${action}</div>
        </div>
    </details>`;
}

function renderTheChatEvolutionGuide(data) {
    const tc = data?.the_chat;
    const owned = Array.isArray(data?.so_huu) ? data.so_huu : [];
    const evos = Array.isArray(data?.tien_hoa) ? data.tien_hoa : [];

    const ownedHtml = owned.map(x => renderTheChatOwnedAccordion(x, Number(x.id) === Number(tc?.id))).join('');
    const evoHtml = evos.length
        ? evos.map(renderTheChatEvolutionAccordion).join('')
        : '<div class="mode-info">Thể Chất hiện tại đã ở phẩm cao nhất hoặc chưa có nhánh tiến hóa được cấu hình.</div>';

    return `
        <details class="the-chat-section-accordion" open>
            <summary><span>1. 🧬 Thể Chất đang sử dụng</span><small>Bấm để thu gọn / mở ra</small></summary>
            <div class="the-chat-section-content">
                <div class="the-chat-detail-head">
                    <div><h3>${socialEsc(tc?.ten || 'Thể Chất')}</h3><span class="the-chat-grade grade-${socialEsc(tc?.pham_chat || '')}">${socialEsc(tc?.ten_pham_chat || '')}</span></div>
                    ${Number.isFinite(Number(tc?.ti_le_rieng)) ? `<small>Tỷ lệ thức tỉnh riêng: ${Number(tc.ti_le_rieng).toLocaleString('vi-VN', {maximumFractionDigits: 6})}%</small>` : ''}
                </div>
                ${tc?.mo_ta ? `<p class="the-chat-description">${socialEsc(tc.mo_ta)}</p>` : ''}
                ${renderTheChatEffectGrid(tc)}
            </div>
        </details>

        <details class="the-chat-section-accordion">
            <summary><span>2. 📚 Thể Chất đã sở hữu</span><small>${owned.length} loại · bấm để mở</small></summary>
            <div class="the-chat-section-content">
                <p class="muted">Bấm vào tên từng Thể Chất để xem hiệu ứng. Bạn có thể chuyển đổi tự do giữa các Thể Chất đã sở hữu mà không mất Tu Vi.</p>
                <div class="the-chat-owned-accordion-list">${ownedHtml || '<div class="mode-info">Chưa có dữ liệu.</div>'}</div>
            </div>
        </details>

        <details class="the-chat-section-accordion">
            <summary><span>3. ☯ Tiến hóa Thể Chất</span><small>${evos.length} nhánh · bấm để mở</small></summary>
            <div class="the-chat-section-content">
                <div class="the-chat-reset-warning">${socialEsc(data?.canh_bao_tien_hoa || '')}</div>
                <p class="muted">Mỗi Thể Chất bên dưới là một mục riêng. Bấm vào để xem buff, vật phẩm, Cảnh Giới, Công Pháp yêu cầu và hướng dẫn tiến hóa.</p>
                <div class="the-chat-evolution-accordion-list">${evoHtml}</div>
            </div>
        </details>`;
}

async function openTheChatDetail() {
    const modal = $('theChatDetailModal');
    const body = $('theChatDetailBody');
    if (!modal || !body) return;
    const tc = player?.the_chat_chi_tiet;
    if (!tc) { toast('Bạn chưa thức tỉnh Thể Chất.', true); return; }
    modal.classList.remove('hidden');
    document.body.classList.add('the-chat-modal-open');
    body.innerHTML = '<div class="mode-info">Đang kiểm tra nhánh tiến hóa và điều kiện...</div>';
    try {
        const data = await api('/api/the-chat?_=' + Date.now());
        body.innerHTML = renderTheChatEvolutionGuide(data);
    } catch (e) {
        body.innerHTML = `<div class="mode-info">Không tải được dữ liệu tiến hóa: ${socialEsc(e.message || '')}</div>${renderTheChatEffectGrid(tc)}`;
    }
}

async function switchTheChat(targetId) {
    try {
        const r = await api('/api/the-chat/chuyen-doi', {method:'POST', body:JSON.stringify({target_id:Number(targetId)})});
        player = await api('/api/me'); renderPlayer(); toast(r.message); await openTheChatDetail();
    } catch (e) { toast(e.message, true); }
}

async function evolveTheChat(targetId, targetName='') {
    const warning = `Tiến hóa thành ${targetName || 'Thể Chất mới'} sẽ xóa toàn bộ tiến độ Tu Vi/Cảnh Giới hiện tại và đưa bạn về Thối Thể tầng 1, EXP 0. Thể Chất cũ vẫn được giữ để chuyển đổi lại. Bạn chắc chắn muốn tiến hóa?`;
    if (!(await ttConfirm({title:'Tiến hóa Thể Chất', message:warning, confirmText:'Tiến hóa', danger:true, hold:true}))) return;
    try {
        const r = await api('/api/the-chat/tien-hoa', {method:'POST', body:JSON.stringify({target_id:Number(targetId)})});
        player = await api('/api/me'); renderPlayer(); toast(r.message); await openTheChatDetail();
    } catch (e) { toast(e.message, true); }
}

function closeTheChatDetail() {
    $('theChatDetailModal')?.classList.add('hidden');
    document.body.classList.remove('the-chat-modal-open');
}

async function thucTinhTheChat() {
    try {
        const r = await api('/api/the-chat/thuc-tinh', { method: 'POST' });
        player = await api('/api/me');
        renderPlayer();
        const tc = r.the_chat;
        toast(r.message + (tc?.mo_ta ? ` ${tc.mo_ta}` : ''));
    } catch (e) {
        toast(e.message, true);
    }
}

setTimeout(() => {
    if (token) loadCombatState().catch(() => { })
}, 300);

// ===== Inventory JSON + Shop data-driven + Battle Modal =====
let __shopTab = null;
let __cityShopState = null;
let __shopItemsById = {};
let __pendingShopItem = null;
function closeShopQuantity() { $('shopQuantityModal')?.classList.add('hidden'); __pendingShopItem = null; }
function openShopQuantity(shopId) {
    const item = __shopItemsById[String(shopId)]; if (!item) return toast('Vật phẩm cửa hàng không còn tồn tại.', true);
    __pendingShopItem = item; const max = item.stackable ? Math.max(1, Number(item.stock || 1)) : 1;
    $('shopQuantityName').textContent = item.ten || 'Vật phẩm';
    const currency = item.currency || 'Linh Thạch';
    $('shopQuantityInfo').textContent = `Còn ${Number(item.stock || 0).toLocaleString('vi-VN')} · ${Number(item.price || 0).toLocaleString('vi-VN')} ${currency} / món${item.stackable ? '' : ' · Vật phẩm riêng lẻ chỉ mua 1 món/lần'}`;
    const input = $('shopQuantityInput'); input.min = 1; input.max = max; input.value = 1;
    updateShopQuantityTotal(); $('shopQuantityModal').classList.remove('hidden');
}
function updateShopQuantityTotal() {
    if (!__pendingShopItem) return; const max = __pendingShopItem.stackable ? Math.max(1, Number(__pendingShopItem.stock || 1)) : 1;
    const input = $('shopQuantityInput'); let qty = Math.max(1, Math.min(max, Number(input?.value || 1))); if (input && Number(input.value) !== qty) input.value = qty;
    $('shopQuantityTotal').textContent = `Tổng: ${(qty * Number(__pendingShopItem.price || 0)).toLocaleString('vi-VN')} ${__pendingShopItem.currency || 'Linh Thạch'}`;
}
async function confirmShopQuantity() {
    if (!__pendingShopItem) return; const item = __pendingShopItem; const max = item.stackable ? Math.max(1, Number(item.stock || 1)) : 1;
    const qty = Math.max(1, Math.min(max, Number($('shopQuantityInput')?.value || 1))); closeShopQuantity(); await buy(item.shop_id, qty);
}

function statText(i) {
    const p = [];
    if (i.atk) p.push(`Chiến lực +${Math.floor(Number(i.atk))}`);
    if (i.atk_percent) p.push(`Chiến lực +${Math.floor(Number(i.atk_percent))}%`);
    if (i.def) p.push(`Phòng ngự +${Math.floor(Number(i.def))}`);
    if (i.def_percent) p.push(`Phòng ngự +${Math.floor(Number(i.def_percent))}%`);
    if (i.hp) p.push(`Khí huyết +${Math.floor(Number(i.hp))}`);
    if (i.hp_percent) p.push(`Khí huyết +${Math.floor(Number(i.hp_percent))}%`);
    if (i.speed) p.push(`Thân pháp +${Math.floor(Number(i.speed))}`);
    if (i.speed_percent) p.push(`Thân pháp +${Math.floor(Number(i.speed_percent))}%`);
    if (i.crit) p.push(`Bạo kích +${i.crit}%`);
    if (i.crit_damage) p.push(`ST bạo kích +${Math.floor(Number(i.crit_damage))}%`);
    if (i.may_man) p.push(`Khí vận +${Math.floor(Number(i.may_man))}`);
    if (i.cultivate_cd_reduction) p.push(`Chờ Tu luyện -${Math.floor(Number(i.cultivate_cd_reduction))}%`);
    if (i.retreat_exp_bonus) p.push(`EXP Bế Quan +${Math.floor(Number(i.retreat_exp_bonus))}%`);
    if (i.regen_amount_bonus) p.push(`Lượng hồi ngoài chiến đấu +${Math.floor(Number(i.regen_amount_bonus))}%`);
    if (i.regen_speed_bonus) p.push(`Tốc độ hồi ngoài chiến đấu +${Math.floor(Number(i.regen_speed_bonus))}%`);
    if (i.respawn_hp_bonus) p.push(`HP hồi thêm khi thất bại +${Math.floor(Number(i.respawn_hp_bonus))}%`);
    if (i.home_luck_bonus) p.push(`Khí vận Động Phủ +${Math.floor(Number(i.home_luck_bonus))}`);
    return p.join(' · ');
}
function optionLine(i, cls = 'option-line') { const t = statText(i); return t ? `<p class="${cls}">${alchemyEsc(t)}</p>` : ''; }
function qtyInput(id, max, value = 1) { max = Math.max(1, Number(max || 1)); return `<label class="shop-qty">SL <input id="${id}" type="number" min="1" max="${max}" value="${Math.min(max, Math.max(1, Number(value || 1)))}"></label>`; }
loadInventory = async function () {
    if (!token) return;
    try {
        const r = await api('/api/inventory');
        $('inventoryGrid').innerHTML = r.items.length ? r.items.map(i => {
            const equip = Number(i.type) >= 1 && Number(i.type) <= 6;
            const buttons = i.equipped ?
                `<button class="ghost small" onclick="unequipItem('${String(i.type)}')">Tháo</button>` :
                equip ? `<button class="blue small" onclick="equip('${i.vp_key}')">Trang bị</button><button class="purple small" onclick="enhanceItem('${i.vp_key}')">Cường hóa</button>` : '';
            return `<div class="item"><div class="icon">${itemIcon(i.slot)}</div><h4>${i.ten}${i.enhance ? ' +' + i.enhance : ''}</h4><span style="color:${i.do_tinh_khiet_mau || '#f4f4f4'}">${i.pham_cap_ten || 'Chưa có phẩm cấp'} · ${i.slot} · ${i.do_tinh_khiet_ten || 'Hạ phẩm'} ${Number(i.do_tinh_khiet || 0)}%</span>${optionLine(i)}<footer><span>${i.equipped ? '✅ Đang mặc' : 'x' + i.qty}</span><span>${buttons}</span></footer></div>`
        }).join('') : (r.combat_inventory_limited ? '<p class="muted">Khi đang chiến đấu/Lịch Luyện/Bí Cảnh, Nhẫn Không Gian chỉ hiển thị Đan Dược.</p>' : ttEmpty('Nhẫn Không Gian đang trống.', 'Vật phẩm rơi ra khi Lịch Luyện và đi Bí Cảnh.'));
    } catch (e) {
        $('inventoryGrid').innerHTML = `<p class="muted">${e.message}</p>`
    }
};
equip = async function (id) {
    try {
        const r = await api('/api/equip/' + encodeURIComponent(id), {
            method: 'POST'
        });
        player = r.player;
        renderPlayer();
        toast(r.message);
        await loadInventory()
    } catch (e) {
        toast(e.message, true)
    }
};
async function unequipItem(slot) {
    try {
        const r = await api('/api/unequip/' + encodeURIComponent(slot), {
            method: 'POST'
        });
        player = r.player;
        renderPlayer();
        toast(r.message);
        await loadInventory()
    } catch (e) {
        toast(e.message, true)
    }
}
async function enhanceItem(vpKey) {
    await openForgeEnhancePanel(vpKey);
}
loadShop = async function (tabId = null) {
    if (!token) return;
    __cityShopState = null;
    const tabsEl = $('shopTabs'),
        gridEl = $('shopGrid');
    if (!tabsEl || !gridEl) {
        toast('Cửa hàng hiện tại chưa có trang bị.', true);
        return
    }
    try {
        if (tabId !== null) __shopTab = Number(tabId);
        const q = __shopTab === null ? '' : '?tab_id=' + __shopTab;
        const r = await api('/api/shop' + q);
        const tabs = Array.isArray(r.tabs) ? r.tabs : [];
        const items = Array.isArray(r.items) ? r.items : [];
        __shopItemsById = {}; items.forEach(i => __shopItemsById[String(i.shop_id)] = i);
        if (__shopTab === null && tabs.length) __shopTab = Number(tabs[0].id_tab_shop);
        tabsEl.innerHTML = tabs.map(t => `<button class="ghost small ${Number(t.id_tab_shop) === __shopTab ? 'active' : ''}" onclick="loadShop(${t.id_tab_shop})">${t.ten_tab_shop}</button>`).join('');
        if (tabId === null && tabs.length && items.some(i => Number(i.tab_id) !== __shopTab)) return loadShop(__shopTab);
        gridEl.innerHTML = items.length ? items.map(i => `<div class="item"><div class="icon">${itemIcon(i.slot)}</div><h4>${alchemyEsc(i.ten)}</h4><span>${alchemyEsc(i.pham_cap_ten || 'Chưa có phẩm cấp')} · ${alchemyEsc(i.slot || '')}</span>${optionLine(i)}<footer class="shop-footer"><b>${Number(i.price).toLocaleString('vi-VN')} ${alchemyEsc(i.currency || 'Linh Thạch')}</b><button class="gold small" onclick="openShopQuantity(${i.shop_id})">Mua</button></footer></div>`).join('') : '<p class="muted">Cửa hàng hiện tại chưa có trang bị.</p>';
    } catch (e) {
        tabsEl.innerHTML = '';
        gridEl.innerHTML = '<p class="muted">Cửa hàng hiện tại chưa có trang bị.</p>';
    }
};
buy = async function (shop_id, quantity = 1) {
    try {
        quantity = Math.max(1, Number(quantity || 1));
        const r = await api('/api/shop/buy', {
            method: 'POST',
            body: JSON.stringify({ shop_id, quantity })
        });
        player = r.player;
        renderPlayer();
        toast(r.message);
        await loadInventory();
        if (__cityShopState) await loadCityShop(__cityShopState.tabId, __cityShopState.menuKey);
        else await loadShop(__shopTab)
    } catch (e) {
        toast(e.message, true)
    }
};

function skillTypeName(v) {
    return ({
        0: 'Tấn công',
        1: 'Hồi phục',
        2: 'Phòng thủ',
        3: 'Tăng cường',
        4: 'Khống chế'
    })[Number(v)] || 'Kỹ năng'
}

function skillStatName(v) {
    const k=String(v||'').toLowerCase();
    return ({atk:'Chiến lực',def:'Phòng ngự',hp:'Khí huyết',toc_do:'Thân pháp',speed:'Thân pháp',may_man:'Khí vận',noi_nang:'Nội năng',ti_le_bao_kich:'Tỷ lệ bạo kích',sat_thuong_bao_kich:'Sát thương bạo kích'})[k] || String(v||'Chỉ số');
}
function richSkillDescription(v) { return socialEsc(v||'').replace(/\r?\n/g,'<br>'); }
function pillBuffTime(sec){sec=Math.max(0,Number(sec||0));const m=Math.floor(sec/60),h=Math.floor(m/60);return h?`${h} giờ ${m%60} phút`:`${Math.max(1,m)} phút`;}
function renderPillBuffPayload(d){
    const rows=d?.buffs||[];
    if(!rows.length)return '<b>💊 Hiệu lực Linh Đan</b><br><span class="muted">Hiện không có Linh Đan duy trì hiệu lực.</span>';
    return '<b>💊 Hiệu lực Linh Đan hiện tại</b><br>'+rows.map(x=>{const remain=Number(x.expires_at||0)>0?`còn ${pillBuffTime(x.seconds_left)}`:'đến lần Đột Phá/Độ Kiếp kế tiếp';return `<div style="margin-top:5px"><b>${socialEsc(x.label)}</b> ${socialEsc(x.display)} · ${socialEsc(x.source)} [${Number(x.purity_percent)}%] · ${remain}</div>`}).join('');
}
async function toggleGlobalPillBuffs(){const el=$('globalPillBuffs');if(!el)return;const opening=el.classList.contains('hidden');el.classList.toggle('hidden',!opening);if(opening){try{el.innerHTML=renderPillBuffPayload(await api('/api/pills/buffs'));}catch(e){el.textContent=e.message}}}
async function refreshCombatPillBuffs(){const el=$('combatPillBuffs');if(!el||el.classList.contains('hidden'))return;try{el.innerHTML=renderPillBuffPayload(await api('/api/combat/buffs'));}catch(e){el.textContent=e.message}}
async function toggleCombatPillBuffs(){const el=$('combatPillBuffs');if(!el)return;const opening=el.classList.contains('hidden');el.classList.toggle('hidden',!opening);if(opening)await refreshCombatPillBuffs();}
async function refreshDungeonPillBuffs(){const el=$('dungeonPillBuffs');if(!el||el.classList.contains('hidden'))return;try{el.innerHTML=renderPillBuffPayload(await api('/api/dungeon/pill-buffs'));}catch(e){el.textContent=e.message}}
async function toggleDungeonPillBuffs(){const el=$('dungeonPillBuffs');if(!el)return;const opening=el.classList.contains('hidden');el.classList.toggle('hidden',!opening);if(opening)await refreshDungeonPillBuffs();}
async function refreshCombatCurrentStats(){const el=$('combatCurrentStats');if(!el||el.classList.contains('hidden'))return;try{const d=await api('/api/combat/stats'),b=d.base||{},x=d.skill_bonus||{};const line=(n,v,k,fmt=false)=>{const base=fmt?(Number(v||0)*100).toFixed(1)+'%':Number(v||0).toLocaleString('vi-VN');const bv=Number(x[k]||0);const add=bv?` <b>+${fmt?(bv*100).toFixed(1)+'%':Math.floor(bv).toLocaleString('vi-VN')}</b>`:'';return `<div>${n}: <b>${base}</b>${add}</div>`};el.innerHTML='<b>📊 Chỉ số hiện tại</b><br><span class="muted">Số đầu là chỉ số mặc định hiện có (đã gồm trang bị/Linh Đan); phần + là buff kỹ năng trong trận.</span>'+line('Chiến lực',b.atk,'atk')+line('Phòng ngự',b.def,'def')+line('Khí huyết tối đa',b.hp_max,'hp_max')+line('Thân pháp',b.toc_do,'toc_do')+line('Nội năng tối đa',b.noi_nang_max,'noi_nang_max')+line('May mắn chiến đấu',b.may_man,'may_man')+line('Tỷ lệ bạo kích',b.ti_le_bao_kich,'ti_le_bao_kich',true)+line('Sát thương bạo kích',b.sat_thuong_bao_kich,'sat_thuong_bao_kich',true);}catch(e){el.textContent=e.message}}
async function toggleCombatCurrentStats(){const el=$('combatCurrentStats');if(!el)return;const opening=el.classList.contains('hidden');el.classList.toggle('hidden',!opening);if(opening)await refreshCombatCurrentStats();}
openSkillPicker = async function () {
    try {
        const r = await api('/api/combat/skills');
        const titleEl = $('pickerTitle'),
            gridEl = $('pickerGrid'),
            pickerEl = $('combatPicker');
        if (!titleEl || !gridEl || !pickerEl) {
            toast('Không thể mở bảng kỹ năng.', true);
            return
        }
        titleEl.textContent = 'Kỹ năng chủ động';
        gridEl.innerHTML = r.skills.length ? r.skills.map(s => `<div class="item skill-combat-card ${s.cooldown_left > 0 ? 'skill-cooldown' : ''}"><div class="skill-cd-badge ${s.cooldown_left > 0 ? '' : 'hidden'}">${s.cooldown_left}</div><h4>${s.ten}</h4><div class="combat-skill-meta"><b>${skillTypeName(s.kha_nang)}</b> · Dùng ${skillStatName(s.chi_so)} × ${Number(s.thong_so)}<br>⚡ ${s.noinang} Nội năng · ⏳ ${s.cooldown_left ? s.cooldown_left + ' lượt còn lại' : s.hoi_chieu + ' lượt hồi'}<div class="muted" style="margin-top:6px;line-height:1.55">${richSkillDescription(s.mo_ta)}</div></div><footer><span>${s.cooldown_left > 0 ? 'Đang hồi' : s.usable ? 'Sẵn sàng' : 'Chưa thể dùng'}</span><button class="purple small" ${s.usable ? '' : 'disabled'} onclick="combatSkill('${s.key}')">Dùng</button></footer></div>`).join('') : '<p class="muted">Bạn chưa học kỹ năng chủ động nào.</p>';
        pickerEl.classList.remove('hidden');
    } catch (e) {
        toast(e.message, true)
    }
};
openCombatBag = async function () {
    try {
        const r = await api('/api/combat/items');
        $('pickerTitle').textContent = 'Nhẫn Không Gian';
        $('pickerGrid').innerHTML = r.items.length ? r.items.map(i => `<div class="item"><div class="icon">🧪</div><h4>${socialEsc(i.ten)}</h4><p>${socialEsc(i.do_tinh_khiet_ten||'')} ${Number(i.do_tinh_khiet||0)}% · x${i.qty}</p><details class="pill-effect-detail"><summary>💊 Xem tác dụng</summary><p class="muted">${socialEsc(i.mo_ta||'Chưa có mô tả hiệu ứng.').replace(/\r?\n/g,'<br>')}</p></details><footer><span>${socialEsc(i.pham_cap_ten || '')} · mất 1 lượt</span><button class="blue small" onclick="combatItem('${i.vp_key}')">Sử dụng</button></footer></div>`).join('') : '<p class="muted">Không có vật phẩm tiêu hao có thể dùng.</p>';
        $('combatPicker').classList.remove('hidden')
    } catch (e) {
        toast(e.message, true)
    }
};

renderBattle = function (b) {
    const active = !!(b && b.active);
    __combatLocked = active;
    document.body.classList.remove('combat-locked');
    document.body.classList.toggle('battle-modal-open', active);
    const modal = $('battleModal'),
        actions = $('combatActions');
    if (modal) modal.classList.toggle('hidden', !active);
    if (actions) actions.classList.toggle('hidden', !active);
    closeCombatPicker();
    const monsterName = $('monsterName'),
        monsterHp = $('monsterHp'),
        playerHp = $('battlePlayerHp'),
        energy = $('battleEnergy'),
        turn = $('battleTurn'),
        logEl = $('combatLog');
    if (active) {
        if (monsterName) monsterName.textContent = b.monster.ten;
        if (monsterHp) monsterHp.textContent = `HP ${b.monster.hp}/${b.monster.hp_max} · Tốc ${b.monster.speed}`;
        if (playerHp) playerHp.textContent = `HP ${b.player_hp}/${player.hp_max}`;
        if (energy) energy.textContent = `Nội năng ${player.noi_nang}/${player.noi_nang_max}`;
        if (turn) turn.textContent = `Lượt ${b.turn}`;
        if (logEl && Array.isArray(b.logs) && b.logs.length) logEl.textContent = b.logs.join('\n');
    } else {
        if (monsterName) monsterName.textContent = 'Chưa có đối thủ';
        if (monsterHp) monsterHp.textContent = 'HP ?';
        if (turn) turn.textContent = 'Kết thúc';
        __vipAutoCombat = false;
    }
    // renderBattle phía dưới là override cuối cùng; phải đồng bộ lại nút VIP ở đây.
    syncVipAutoFightButton();
    if(active){refreshCombatPillBuffs();refreshCombatCurrentStats();}
    else {$('combatPillBuffs')?.classList.add('hidden');$('combatCurrentStats')?.classList.add('hidden');}
};
// Battle modal không phản ứng với ESC/click backdrop; chỉ server response ended mới đóng.
document.addEventListener('keydown', e => {
    if (__combatLocked && e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        toast('Không thể đóng trận chiến bằng ESC.', true)
    }
}, true);
$('battleModal')?.addEventListener('click', e => {
    if (e.target.classList.contains('battle-backdrop')) {
        e.preventDefault();
        toast('Hãy hạ yêu thú, bị đánh bại hoặc chạy trốn thành công để kết thúc trận.', true)
    }
});

// ===== Luyện Đan V5: tự thử công thức =====
let __alchemyData = null;

function alchemyEsc(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    }[c]))
}

function alchemyOptionLabel(x) {
    return `${alchemyEsc(x.ten)} · ${alchemyEsc(x.pham_cap_ten || '')} · ${alchemyEsc(x.do_tinh_khiet_ten || '')} · x${Number(x.so_luong || 1)}`
}

function herbOptions(selected = '') {
    const herbs = __alchemyData?.herbs || [];
    return '<option value="">-- chọn thảo dược --</option>' + herbs.map(h => `<option value="${alchemyEsc(h.vp_key)}" ${String(h.vp_key) === String(selected) ? 'selected' : ''}>${alchemyOptionLabel(h)}</option>`).join('')
}

function toggleKnownAlchemyRecipes(force) {
    const panel = $('alchemyKnownRecipesPanel');
    const btn = $('alchemyKnownToggle');
    if (!panel || !btn) return;
    const willOpen = typeof force === 'boolean' ? force : panel.classList.contains('hidden');
    panel.classList.toggle('hidden', !willOpen);
    btn.classList.toggle('open', willOpen);
    btn.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
}

function toggleKnownAlchemyRecipe(index) {
    const detail = $(`alchemyKnownDetail_${index}`);
    const btn = $(`alchemyKnownRecipe_${index}`);
    if (!detail || !btn) return;
    const willOpen = detail.classList.contains('hidden');
    detail.classList.toggle('hidden', !willOpen);
    btn.classList.toggle('open', willOpen);
    btn.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
}

function formatAlchemyDuration(seconds) {
    seconds = Math.max(0, Number(seconds || 0));
    if (!seconds) return 'Tác dụng tức thời / không có thời hạn buff';
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const parts = [];
    if (h) parts.push(`${h} giờ`);
    if (m) parts.push(`${m} phút`);
    return parts.join(' ') || `${seconds} giây`;
}

function renderKnownAlchemyRecipes() {
    const box = $('alchemyKnownRecipes');
    if (!box) return;
    const rows = __alchemyData?.cong_thuc_dan_da_biet || [];
    if (!rows.length) {
        box.innerHTML = '<p class="muted alchemy-known-empty">Chưa ghi nhận công thức nào. Hãy học Đan Phương hoặc tự khám phá công thức.</p>';
        return;
    }
    box.innerHTML = rows.map((r, index) => {
        const steps = (r.thu_tu_thao_duoc || []).map(x => {
            const req = [x.pham_cap_toi_thieu, x.do_tinh_khiet_toi_thieu].filter(Boolean).join(' · ');
            return `<div class="alchemy-recipe-step"><span class="recipe-step-no">${Number(x.thu_tu || 0)}</span><div><b>${alchemyEsc(x.ten_thao_duoc || ('VP #' + x.thao_duoc_id))}</b> ×${Number(x.so_luong || 1)}${req ? `<small>Tối thiểu: ${alchemyEsc(req)}</small>` : ''}</div></div>`;
        }).join('');
        const effects = (r.tac_dung || []).length
            ? r.tac_dung.map(x => `<li>${alchemyEsc(x)}</li>`).join('')
            : `<li>${alchemyEsc(r.mo_ta_dan_duoc || 'Đan dược này chưa được cấu hình tác dụng riêng.')}</li>`;
        const success = Number(r.ti_le_thanh_dan ?? 0);
        const explode = Number(r.ti_le_no_lo ?? 0);
        return `<div class="alchemy-known-item">
            <button type="button" id="alchemyKnownRecipe_${index}" class="alchemy-recipe-toggle" onclick="toggleKnownAlchemyRecipe(${index})" aria-expanded="false">
                <span><b>${alchemyEsc(r.ten_dan_duoc || 'Đan dược')}</b>${r.pham_cap_ten ? `<small>${alchemyEsc(r.pham_cap_ten)}</small>` : ''}</span>
                <span class="alchemy-toggle-icon">▾</span>
            </button>
            <div id="alchemyKnownDetail_${index}" class="alchemy-recipe-detail hidden">
                <div class="alchemy-rate-grid">
                    <div class="alchemy-rate success"><small>Tỷ lệ thành đan</small><strong>${success.toLocaleString('vi-VN')}%</strong></div>
                    <div class="alchemy-rate danger"><small>Tỷ lệ nổ lò</small><strong>${explode.toLocaleString('vi-VN')}%</strong></div>
                </div>
                <div class="alchemy-detail-section"><h4>🌿 Công thức</h4>${steps || '<p class="muted">Chưa có dữ liệu nguyên liệu.</p>'}</div>
                <div class="alchemy-detail-section"><h4>✨ Tác dụng đan dược</h4><ul class="alchemy-effect-list">${effects}</ul>${Number(r.thoi_gian_tac_dung_giay || 0) > 0 ? `<small class="alchemy-duration">⏱ ${alchemyEsc(formatAlchemyDuration(r.thoi_gian_tac_dung_giay))}</small>` : ''}</div>
                ${r.mo_ta_cong_thuc ? `<div class="alchemy-recipe-note">${alchemyEsc(r.mo_ta_cong_thuc)}</div>` : ''}
                <small class="alchemy-rate-note">Tỷ lệ trên là tỷ lệ gốc của Đan Phương; lò, trận pháp, phẩm cấp và độ tinh khiết nguyên liệu có thể làm thay đổi tỷ lệ thực tế khi luyện.</small>
                <button type="button" class="ghost danger" onclick="forgetKnownAlchemyRecipe(${Number(r.dan_id || 0)})">🗑 Xóa công thức</button>
            </div>
        </div>`;
    }).join('');
}

async function forgetKnownAlchemyRecipe(danId) {
    if (!danId || !confirm('Xóa công thức này khỏi danh sách đã biết?')) return;
    try {
        const r = await api('/api/alchemy/forget', { method: 'POST', body: JSON.stringify({ dan_id: danId }) });
        toast(r.message || 'Đã xóa công thức.');
        __alchemyData = await api('/api/alchemy');
        renderKnownAlchemyRecipes();
    } catch (e) {
        toast(e.message, true);
    }
}

function professionTimeText(sec) {
    sec = Math.max(0, Number(sec || 0));
    if (sec <= 0) return 'Sẵn sàng.';
    const h = Math.floor(sec / 3600), m = Math.ceil((sec % 3600) / 60);
    return `Đang vận hành · còn ${h > 0 ? h + ' giờ ' : ''}${m} phút`;
}
function renderProfessionCard(prefix, info) {
    info = info || {};
    const cap = Number(info.cap || 1), exp = Number(info.exp || 0), need = Math.max(1, Number(info.exp_can || 1));
    const pct = Math.max(0, Math.min(100, exp / need * 100));
    const lv = $(prefix + 'Level'), ex = $(prefix + 'Exp'), bar = $(prefix + 'Progress'), busy = $(prefix + 'Busy');
    if (lv) lv.textContent = info.rank_name || `Cấp ${cap}`;
    if (ex) ex.textContent = `EXP ${exp.toLocaleString('vi-VN')} / ${need.toLocaleString('vi-VN')}`;
    if (bar) bar.style.width = pct + '%';
    if (busy) busy.textContent = Number(info.remaining || 0) > 0 ? professionTimeText(info.remaining) : 'Sẵn sàng luyện.';
}
async function loadProfessionSummary() {
    if (!token) return;
    try {
        const r = await api('/api/professions');
        renderProfessionCard('danDao', r.dan_dao);
        renderProfessionCard('khiDao', r.khi_dao);
    } catch (e) { }
}

function renumberAlchemySlots() {
    [...document.querySelectorAll('.alchemy-step.free-slot')].forEach((row, i) => {
        const n = row.querySelector('.step-no');
        if (n) n.textContent = i + 1
    })
}

function addAlchemyHerbSlot(selected = '', qty = 1) {
    const box = $('alchemyIngredients');
    if (!box) return;
    const max = Math.max(1, Number(__alchemyData?.max_herb_slots || 10));
    const current = box.querySelectorAll('.alchemy-step.free-slot').length;
    if (current >= max) {
        toast(`Tối đa ${max} bước thảo dược.`, true);
        return
    }
    const row = document.createElement('div');
    row.className = 'alchemy-step free-slot';
    row.innerHTML = `<span class="step-no">${current + 1}</span><select class="alchemy-herb-select" onchange="updateAlchemyPreview()">${herbOptions(selected)}</select><input class="alchemy-herb-qty" type="number" min="1" max="9999" value="${Math.max(1, Number(qty || 1))}" onchange="updateAlchemyPreview()"><button class="ghost alchemy-remove" type="button" title="Bỏ bước này">×</button>`;
    row.querySelector('.alchemy-remove').onclick = () => {
        row.remove();
        renumberAlchemySlots();
        updateAlchemyPreview()
    };
    box.appendChild(row);
    updateAlchemyPreview()
}

function resetAlchemySlots() {
    const box = $('alchemyIngredients');
    if (!box) return;
    box.innerHTML = '';
    const count = Math.min(3, Math.max(1, Number(__alchemyData?.max_herb_slots || 10)));
    for (let i = 0; i < count; i++) addAlchemyHerbSlot();
}
async function openAlchemy() {
    if (__combatLocked) {
        toast('Đang chiến đấu, không thể luyện đan.', true);
        return
    }
    try {
        __alchemyData = await api('/api/alchemy');
        const modal = $('alchemyModal'),
            lo = $('alchemyCauldron'),
            tr = $('alchemyFormation');
        if (!modal || !lo || !tr) {
            toast('Giao diện Luyện Đan chưa tải đầy đủ.', true);
            return
        }
        lo.innerHTML = (__alchemyData.cauldrons || []).length ? __alchemyData.cauldrons.map(x => `<option value="${alchemyEsc(x.vp_key)}">${alchemyOptionLabel(x)}</option>`).join('') : '<option value="">Không có lò luyện đan</option>';
        tr.innerHTML = '<option value="">Không dùng Trận Pháp</option>' + (__alchemyData.formations || []).map(x => `<option value="${alchemyEsc(x.vp_key)}">${alchemyOptionLabel(x)}</option>`).join('');
        const st = $('alchemyStatus');
        if (st) { const pr = __alchemyData.profession || {}; const busy = Number(pr.remaining || 0); st.innerHTML = __alchemyData.retreating ? `🌙 <b>${alchemyEsc(pr.rank_name || (`Đan Đạo cấp ${Number(pr.cap || 1)}`))}</b> · EXP ${Number(pr.exp || 0).toLocaleString('vi-VN')}/${Number(pr.exp_can || 1).toLocaleString('vi-VN')} · đang Bế Quan, cần Xuất Quan trước khi luyện.` : (busy > 0 ? `⏳ <b>${alchemyEsc(pr.rank_name || (`Đan Đạo cấp ${Number(pr.cap || 1)}`))}</b> · EXP ${Number(pr.exp || 0).toLocaleString('vi-VN')}/${Number(pr.exp_can || 1).toLocaleString('vi-VN')} · ${professionTimeText(busy)}.` : `🔥 <b>${alchemyEsc(pr.rank_name || (`Đan Đạo cấp ${Number(pr.cap || 1)}`))}</b> · EXP ${Number(pr.exp || 0).toLocaleString('vi-VN')}/${Number(pr.exp_can || 1).toLocaleString('vi-VN')} · sẵn sàng luyện đan.`); }
        modal.classList.remove('hidden');
        const ar = $('alchemyResult'); if (ar) { ar.textContent = ''; ar.classList.add('hidden'); delete ar.dataset.locked; }
        document.body.classList.add('alchemy-modal-open');
        renderKnownAlchemyRecipes();
        resetAlchemySlots();
    } catch (e) {
        toast(e.message, true)
    }
}

function closeAlchemy() {
    const m = $('alchemyModal');
    if (m) m.classList.add('hidden');
    document.body.classList.remove('alchemy-modal-open')
}

function updateAlchemyPreview() {
    const rows = [...document.querySelectorAll('.alchemy-step.free-slot')];
    const valid = rows.filter(r => r.querySelector('.alchemy-herb-select')?.value && Number(r.querySelector('.alchemy-herb-qty')?.value || 0) > 0);
    const btn = $('alchemyStartBtn');
    if (btn) btn.disabled = !(__alchemyData?.can_start && $('alchemyCauldron')?.value && valid.length > 0 && valid.length === rows.length);
    const result = $('alchemyResult');
    if (result && !result.dataset.locked) { result.textContent = ''; result.classList.add('hidden'); }
}
async function startAlchemy() {
    const lo = $('alchemyCauldron')?.value || '';
    if (!lo) {
        toast('Bạn cần sở hữu Lò Luyện Đan.', true);
        return
    }
    const rows = [...document.querySelectorAll('.alchemy-step.free-slot')];
    if (!rows.length) {
        toast('Hãy cho thảo dược vào lò.', true);
        return
    }
    const ingredients = [];
    for (const row of rows) {
        const key = row.querySelector('.alchemy-herb-select')?.value || '';
        const qty = Number(row.querySelector('.alchemy-herb-qty')?.value || 0);
        if (!key || qty < 1) {
            toast('Mỗi bước phải chọn thảo dược và số lượng hợp lệ.', true);
            return
        }
        ingredients.push({
            vp_key: key,
            so_luong: qty
        });
    }
    const session_key = (crypto?.randomUUID ? crypto.randomUUID() : 'alchemy_' + Date.now() + '_' + Math.random().toString(36).slice(2));
    const btn = $('alchemyStartBtn');
    if (btn) btn.disabled = true;
    try {
        const r = await api('/api/alchemy/start', {
            method: 'POST',
            body: JSON.stringify({
                lo_vp_key: lo,
                tran_phap_vp_key: $('alchemyFormation')?.value || null,
                ingredients,
                session_key
            })
        });
        player = r.player;
        renderPlayer();
        const result = $('alchemyResult');
        if (result) {
            result.dataset.locked = '1';
            result.classList.remove('hidden');
            result.textContent = `${r.message}${r.cong_thuc_nhan_dien ? '\nLoại đan nhận diện: ' + r.cong_thuc_nhan_dien : ''}${r.pham_chat_dan ? '\nPhẩm chất đan: ' + r.pham_chat_dan : ''}`
        }
        showAlchemyResult(r);
        await loadInventory();
        await loadProfessionSummary();
        __alchemyData = await api('/api/alchemy');
        renderKnownAlchemyRecipes();
        resetAlchemySlots();
        if (result) {
            setTimeout(() => {
                delete result.dataset.locked;
                updateAlchemyPreview()
            }, 80)
        }
    } catch (e) {
        toast(e.message, true);
        const result = $('alchemyResult');
        if (result) {
            result.dataset.locked = '1';
            result.classList.remove('hidden');
            result.textContent = e.message;
            setTimeout(() => {
                delete result.dataset.locked;
                updateAlchemyPreview()
            }, 80)
        }
    } finally {
        updateAlchemyPreview()
    }
}

// ===== V10 Luyện Khí: công thức không xét thứ tự =====
let __forgeData = null;

function forgeOptionLabel(x) {
    return `${alchemyEsc(x.ten)} · ${alchemyEsc(x.pham_cap_ten || '')} · ${alchemyEsc(x.do_tinh_khiet_ten || '')} · x${Number(x.so_luong || 1)}`
}

function getSelectedForgeBlueprint() {
    const vpKey = $('forgeBlueprint')?.value || '';
    return (__forgeData?.blueprints || []).find(x => String(x.vp_key) === String(vpKey)) || null
}

function forgeEligibleMaterials(req, usedByKey = {}) {
    return (__forgeData?.materials || []).filter(x =>
        Number(x.id_vp) === Number(req.id_vp) &&
        Number(x.pham_cap_id || 1) >= Number(req.pham_cap_toi_thieu || 1) &&
        Number(x.do_tinh_khiet_id || 1) >= Number(req.do_tinh_khiet_toi_thieu || 1) &&
        Number(x.so_luong || 0) - Number(usedByKey[String(x.vp_key)] || 0) > 0
    ).map(x => ({
        ...x,
        __available: Math.max(0, Number(x.so_luong || 0) - Number(usedByKey[String(x.vp_key)] || 0))
    })).sort((a, b) =>
        Number(a.do_tinh_khiet_id || 1) - Number(b.do_tinh_khiet_id || 1) ||
        Number(a.pham_cap_id || 1) - Number(b.pham_cap_id || 1) ||
        Number(b.__available || 0) - Number(a.__available || 0)
    )
}

function appendForgeRecipeRow(req, owned, qty, statusText, missing = false) {
    const box = $('forgeIngredients');
    if (!box) return;
    const row = document.createElement('div');
    row.className = 'alchemy-step free-slot forge-step';
    row.dataset.requiredId = String(req.id_vp || '');
    row.dataset.requiredQty = String(Math.max(1, Number(req.so_luong || 1)));

    let optionHtml;
    if (owned) {
        optionHtml = `<option value="${alchemyEsc(owned.vp_key)}" selected>${forgeOptionLabel(owned)}</option>`;
    } else {
        optionHtml = `<option value="" selected>${alchemyEsc(req.ten || ('Khoáng vật ' + req.id_vp))} · Không có</option>`;
    }

    row.innerHTML = `
        <span class="step-no">${box.children.length + 1}</span>
        <select class="forge-material-select" disabled>${optionHtml}</select>
        <input class="forge-material-qty" type="number" min="0" max="9999" value="${Math.max(0, Number(qty || 0))}" readonly>
        <span class="muted">${alchemyEsc(statusText || '')}</span>
    `;
    if (missing) row.classList.add('forge-material-missing');
    box.appendChild(row)
}

function applyForgeBlueprintRecipe() {
    const box = $('forgeIngredients');
    const hint = $('forgeRecipeHint');
    if (!box) return;
    box.innerHTML = '';

    const blueprint = getSelectedForgeBlueprint();
    const recipe = blueprint?.cong_thuc;
    const requirements = Array.isArray(recipe?.nguyen_lieu) ? recipe.nguyen_lieu : [];

    if (!blueprint) {
        if (hint) hint.textContent = 'Hãy chọn một Bản Vẽ.';
        updateForgePreview();
        return
    }
    if (!recipe || !requirements.length) {
        if (hint) hint.textContent = 'Bản Vẽ này chưa có dữ liệu nguyên liệu trong công thức Luyện Khí.';
        updateForgePreview();
        return
    }

    let allEnough = true;
    const usedByKey = {};
    for (const req of requirements) {
        const need = Math.max(1, Number(req.so_luong || 1));
        const candidates = forgeEligibleMaterials(req, usedByKey);
        const totalHave = candidates.reduce((sum, x) => sum + Math.max(0, Number(x.__available || 0)), 0);

        // Nếu tổng khoáng vật phù hợp không đủ, giữ đúng một ô với số lượng 0
        // để người chơi nhìn thấy ngay loại nguyên liệu còn thiếu.
        if (totalHave < need) {
            allEnough = false;
            const best = candidates[0] || null;
            appendForgeRecipeRow(
                req,
                best,
                0,
                `Thiếu · Có ${totalHave.toLocaleString('vi-VN')}/${need.toLocaleString('vi-VN')}`,
                true
            );
            continue
        }

        // Tự chia số lượng cần dùng qua nhiều stack nếu một stack không đủ.
        let remain = need;
        for (const owned of candidates) {
            if (remain <= 0) break;
            const use = Math.min(remain, Math.max(0, Number(owned.__available || 0)));
            if (use <= 0) continue;
            appendForgeRecipeRow(
                req,
                owned,
                use,
                `Tự nạp ${use.toLocaleString('vi-VN')} · Cần tổng ${need.toLocaleString('vi-VN')}`
            );
            usedByKey[String(owned.vp_key)] = Number(usedByKey[String(owned.vp_key)] || 0) + use;
            remain -= use
        }
    }

    if (hint) {
        const chance = Number(recipe.ti_le_thanh_cong || 0);
        const names = requirements.map(x => `${alchemyEsc(x.ten || ('Khoáng vật ' + x.id_vp))} ×${Number(x.so_luong || 1).toLocaleString('vi-VN')}`).join(' · ');
        hint.innerHTML = `<b>${alchemyEsc(recipe.ten || blueprint.ten || 'Công thức Luyện Khí')}</b>${chance ? ` · Tỷ lệ cơ bản ${chance}%` : ''}<br>${names}${allEnough ? '<br>✅ Đã tự nạp đủ nguyên liệu đang có.' : '<br>⚠️ Có nguyên liệu còn thiếu; ô tương ứng được để 0.'}`;
    }
    updateForgePreview()
}

function resetForgeSlots() {
    applyForgeBlueprintRecipe()
}

async function openForging() {
    if (__combatLocked) {
        toast('Đang chiến đấu, không thể Luyện Khí.', true);
        return
    }
    try {
        __forgeData = await api('/api/forging');
        const modal = $('forgeModal'),
            lo = $('forgeFurnace'),
            bv = $('forgeBlueprint'),
            tr = $('forgeFormation');
        if (!modal || !lo || !bv || !tr) {
            toast('Giao diện Luyện Khí chưa tải đầy đủ.', true);
            return
        }
        lo.innerHTML = (__forgeData.furnaces || []).length ? __forgeData.furnaces.map(x => `<option value="${alchemyEsc(x.vp_key)}">${forgeOptionLabel(x)}</option>`).join('') : '<option value="">Không có Lò Luyện Khí</option>';
        bv.innerHTML = (__forgeData.blueprints || []).length ? __forgeData.blueprints.map(x => `<option value="${alchemyEsc(x.vp_key)}">${forgeOptionLabel(x)}</option>`).join('') : '<option value="">Không có Bản Vẽ</option>';
        tr.innerHTML = '<option value="">Không dùng Trận Pháp</option>' + (__forgeData.formations || []).map(x => `<option value="${alchemyEsc(x.vp_key)}">${forgeOptionLabel(x)}</option>`).join('');
        bv.onchange = applyForgeBlueprintRecipe;
        const fr = $('forgeResult'); if (fr) { fr.textContent = ''; fr.classList.add('hidden'); }
        const st = $('forgeStatus');
        if (st) { const pr = __forgeData.profession || {}; const busy = Number(pr.remaining || 0); st.innerHTML = __forgeData.retreating ? `🌙 <b>${alchemyEsc(pr.rank_name || (`Khí Đạo cấp ${Number(pr.cap || 1)}`))}</b> · EXP ${Number(pr.exp || 0).toLocaleString('vi-VN')}/${Number(pr.exp_can || 1).toLocaleString('vi-VN')} · đang Bế Quan, cần Xuất Quan trước khi rèn.` : (busy > 0 ? `⏳ <b>${alchemyEsc(pr.rank_name || (`Khí Đạo cấp ${Number(pr.cap || 1)}`))}</b> · EXP ${Number(pr.exp || 0).toLocaleString('vi-VN')}/${Number(pr.exp_can || 1).toLocaleString('vi-VN')} · ${professionTimeText(busy)}.` : `🔨 <b>${alchemyEsc(pr.rank_name || (`Khí Đạo cấp ${Number(pr.cap || 1)}`))}</b> · EXP ${Number(pr.exp || 0).toLocaleString('vi-VN')}/${Number(pr.exp_can || 1).toLocaleString('vi-VN')} · sẵn sàng Luyện Khí.`); }
        modal.classList.remove('hidden');
        document.body.classList.add('forge-modal-open');
        resetForgeSlots()
    } catch (e) {
        toast(e.message, true)
    }
}

function closeForging() {
    const m = $('forgeModal');
    if (m) m.classList.add('hidden');
    document.body.classList.remove('forge-modal-open')
}

function updateForgePreview() {
    const rows = [...document.querySelectorAll('.forge-step')];
    const valid = rows.filter(r => r.querySelector('.forge-material-select')?.value && Number(r.querySelector('.forge-material-qty')?.value || 0) > 0);
    const blueprint = getSelectedForgeBlueprint();
    const reqs = Array.isArray(blueprint?.cong_thuc?.nguyen_lieu) ? blueprint.cong_thuc.nguyen_lieu : [];
    const btn = $('forgeStartBtn');
    if (btn) btn.disabled = !(
        __forgeData?.can_start &&
        $('forgeFurnace')?.value &&
        $('forgeBlueprint')?.value &&
        reqs.length > 0 &&
        valid.length > 0 &&
        valid.length === rows.length
    )
}
async function startForging() {
    const lo = $('forgeFurnace')?.value || '';
    if (!lo) {
        toast('Bạn cần sở hữu Lò Luyện Khí.', true);
        return
    }
    const bv = $('forgeBlueprint')?.value || '';
    if (!bv) {
        toast('Luyện Khí bắt buộc phải có Bản Vẽ.', true);
        return
    }
    const rows = [...document.querySelectorAll('.forge-step')];
    if (!rows.length) {
        toast('Hãy cho khoáng vật vào lò.', true);
        return
    }
    const ingredients = [];
    for (const row of rows) {
        const key = row.querySelector('.forge-material-select')?.value || '',
            qty = Number(row.querySelector('.forge-material-qty')?.value || 0);
        if (!key || qty < 1) {
            toast('Mỗi ô phải chọn khoáng vật và số lượng hợp lệ.', true);
            return
        }
        ingredients.push({
            vp_key: key,
            so_luong: qty
        })
    }
    const session_key = (crypto?.randomUUID ? crypto.randomUUID() : 'forge_' + Date.now() + '_' + Math.random().toString(36).slice(2));
    try {
        const r = await api('/api/forging/start', {
            method: 'POST',
            body: JSON.stringify({
                lo_vp_key: lo,
                ban_ve_vp_key: bv,
                tran_phap_vp_key: $('forgeFormation')?.value || null,
                ingredients,
                session_key
            })
        });
        player = r.player;
        renderPlayer();
        $('forgeResult').textContent = r.message; $('forgeResult').classList.remove('hidden');
        showForgingResult(r);
        await loadInventory();
        await loadProfessionSummary();
        __forgeData = await api('/api/forging');
        resetForgeSlots()
    } catch (e) {
        $('forgeResult').textContent = e.message; $('forgeResult').classList.remove('hidden');
        toast(e.message, true)
    }
}


// ===== V35 Sản Vật / Cường hóa / Tiến hóa tách riêng =====
async function loadResources() {
    if (!token) return;
    const cards = $('resourceCards'), status = $('resourceStatus');
    if (!cards || !status) return;
    try {
        const r = await api('/api/san-vat?_=' + Date.now()), states = r.states || {}, pr = r.profession || {};
        const playerState = states.player || null, petState = states.pet || null;
        const cap = Number(pr.cap || 1), exp = Number(pr.exp || 0), need = Math.max(1, Number(pr.exp_can || 1));
        const level = $('resourceLevel'), ex = $('resourceExp'), bar = $('resourceProgress'), yieldEl = $('resourceYield');
        if (level) level.textContent = pr.rank_name || `Sản Vật cấp ${cap}`;
        if (ex) ex.textContent = `EXP ${exp.toLocaleString('vi-VN')} / ${need.toLocaleString('vi-VN')}`;
        if (bar) bar.style.width = Math.max(0, Math.min(100, exp / need * 100)) + '%';
        if (yieldEl) yieldEl.textContent = `Sản lượng ${Number(pr.qty_min || 1)}–${Number(pr.qty_max || 3)} / lần`;
        const petOptions = (r.resource_pets || []).map(p => `<option value="${Number(p.id)}">${ICON_PET} ${alchemyEsc(p.ten)} · ${alchemyEsc(p.pham_cap)} · No ${Number(p.do_no)}/100</option>`).join('');
        const anyBusy = !!(playerState || petState), vip = !!r.isvip;
        const mk = (x, icon) => `<div class="alchemy-teaser"><b>${icon} ${alchemyEsc(x.ten)}</b><p class="muted">Map này mở nhóm Sản vật phẩm cấp ${Number(r.grade || 1)}.</p><div class="resource-v52-actions"><button class="${x.loai === 'thao_duoc' ? 'gold' : 'blue'}" ${playerState || (!vip && anyBusy) ? 'disabled' : ''} onclick="startResourceSearch('${x.loai}', false)">🧍 Tự mình đi</button><label class="resource-pet-pick">Phái Linh Thú<select id="resourcePet-${x.loai}" ${petState || (!vip && anyBusy) ? 'disabled' : ''}><option value="">Chọn Linh Thú</option>${petOptions}</select></label><button class="purple" ${petState || (!vip && anyBusy) || !(r.resource_pets || []).length ? 'disabled' : ''} onclick="startResourceSearch('${x.loai}', true)">${ICON_PET} Cử Linh Thú</button></div></div>`;
        cards.innerHTML = mk(r.thao_duoc, '🌿') + mk(r.khoang_vat, '⛏️');
        const line = (st, slot) => {
            if (!st) return '';
            const who = slot === 'pet' ? `${ICON_PET} ${alchemyEsc(st.linh_thu_ten || 'Linh Thú')}` : '🧍 Bản thân';
            if (st.ready) return `<div class="mode-info">✅ <b>${who}</b> đã hoàn tất tại <b>${alchemyEsc(st.map_ten)}</b>. <button class="gold small" onclick="claimResourceSearch('${slot}')">Nhận Sản vật</button></div>`;
            return `<div class="mode-info">⏳ <b>${who}</b> đang ở <b>${alchemyEsc(st.map_ten)}</b> · còn khoảng <b>${Math.ceil(Number(st.remaining || 0)/60)} phút</b>.</div>`;
        };
        if (!anyBusy) status.innerHTML = vip ? 'VIP có thể đồng thời tự đi 1 nơi và cử 1 Linh Thú tới 1 nơi khác.' : 'Chưa có chuyến tìm kiếm. Tu sĩ thường chỉ có thể thực hiện 1 chuyến tại một thời điểm.';
        else status.innerHTML = line(playerState,'player') + line(petState,'pet');
    } catch (e) { status.textContent = e.message; cards.innerHTML = '' }
}

async function startResourceSearch(loai, usePet=false) {
    let linh_thu_id = null;
    if (usePet) {
        const sel = $('resourcePet-' + loai), raw = sel ? sel.value : '';
        if (!raw) return toast('Hãy chọn Linh Thú muốn cử đi.', true);
        linh_thu_id = Number(raw);
    }
    try { const r = await api('/api/san-vat/start', { method: 'POST', body: JSON.stringify({ loai, linh_thu_id }) }); toast(r.message); await loadResources(); if (linh_thu_id) await loadPets(); }
    catch (e) { toast(e.message, true) }
}
async function claimResourceSearch(slot='') {
    try { const r = await api('/api/san-vat/claim?slot=' + encodeURIComponent(slot), { method: 'POST' }); showResourceResult(r); if (r.player) { player = r.player; renderPlayer() } await loadInventory(); await loadResources(); await loadPets(); }
    catch (e) { toast(e.message, true) }
}

function closeEnhancePanel() { const m = $('enhanceModal'); if (m) m.classList.add('hidden'); }
function closeEvolutionPanel() { const m = $('evolutionModal'); if (m) m.classList.add('hidden'); }
async function openForgeEnhancePanel(focusKey = '') {
    if (__combatLocked) return toast('Đang chiến đấu, không thể cường hóa.', true);
    try {
        const r = await api('/api/inventory');
        const items = (r.items || []).filter(i => Number(i.type) >= 1 && Number(i.type) <= 6 && !i.equipped);
        const modal = $('enhanceModal'), list = $('enhanceList'), detail = $('enhanceDetail');
        if (!modal || !list || !detail) return toast('Giao diện Cường hóa chưa tải đầy đủ.', true);
        modal.classList.remove('hidden');
        list.innerHTML = items.length ? items.map(i => `<div class="item equip-slot-card" onclick="showEnhance('${alchemyEsc(i.vp_key)}')"><div class="icon">${itemIcon(i.slot)}</div><h4>${alchemyEsc(i.ten)} +${Number(i.enhance || 0)}</h4><span style="color:${i.do_tinh_khiet_mau || '#f4f4f4'}">${alchemyEsc(i.pham_cap_ten || '')} · ${alchemyEsc(i.do_tinh_khiet_ten || '')} ${Number(i.do_tinh_khiet || 0)}%</span><p>${statText(i)}</p></div>`).join('') : ttEmpty('Không có trang bị đã tháo để cường hóa.', 'Chỉ trang bị đang nằm trong Giới Chỉ mới cường hóa được. Hãy tháo trang bị ra trước.');
        detail.innerHTML = 'Chọn một trang bị để xem cấp kế tiếp, tỷ lệ và nguyên liệu.';
        if (focusKey) await showEnhance(focusKey);
    } catch (e) { toast(e.message, true) }
}
async function showEnhance(vpKey) {
    try {
        const r = await api('/api/enhance/' + encodeURIComponent(vpKey)), x = r.info || {};
        const d = $('enhanceDetail'); if (!d) return;
        if (x.max) { d.innerHTML = `<b>🔥 Đã đạt cấp cường hóa tối đa +${Number(x.cap || 0)}.</b>`; return }
        const recipeMats = Array.isArray(x.recipe_materials) ? x.recipe_materials : [];
        const recipeHtml = recipeMats.length
            ? `<br>Nguyên liệu chế tạo (50% công thức):<br>${recipeMats.map(m => `• ${alchemyEsc(m.ten || ('#' + m.id_vp))}: <b>${Number(m.dang_co || 0).toLocaleString('vi-VN')}/${Number(m.so_luong || 0).toLocaleString('vi-VN')}</b>`).join('<br>')}`
            : '';
        const canAfford = x.can_afford !== undefined ? !!x.can_afford : (Number(x.have || 0) >= Number(x.cost || 0));
        d.innerHTML = `<b>🔥 +${Number(x.cap || 0)} → +${Number(x.next_cap || 0)}</b><br>Tỷ lệ thành công: <b>${(Number(x.rate || 0) * 100).toFixed(2)}%</b>${Number(x.luck_bonus_percent || 0) > 0 ? ` · May mắn +${Number(x.luck_bonus_percent).toFixed(3)}%` : ''}<br>Đá Cường Hóa: <b>${Number(x.have || 0).toLocaleString('vi-VN')}/${Number(x.cost || 0).toLocaleString('vi-VN')}</b>${recipeHtml}<br><span class="muted">Thất bại mất cả Đá Cường Hóa và nguyên liệu chế tạo.</span><div class="actions"><button class="purple" ${canAfford ? '' : 'disabled'} onclick="enhanceFromPanel('${alchemyEsc(vpKey)}')">🔥 Cường hóa</button></div>`;
    } catch (e) { toast(e.message, true) }
}
async function enhanceFromPanel(vpKey) {
    try { const r = await api('/api/enhance/' + encodeURIComponent(vpKey), { method: 'POST' }); if (r.player) { player = r.player; renderPlayer() } toast(r.message); await loadInventory(); await openForgeEnhancePanel(vpKey) }
    catch (e) { toast(e.message, true); await showEnhance(vpKey) }
}
async function openForgeEvolutionPanel(focusKey = '') {
    if (__combatLocked) return toast('Đang chiến đấu, không thể tiến hóa.', true);
    try {
        const r = await api('/api/inventory');
        const items = (r.items || []).filter(i => Number(i.type) >= 1 && Number(i.type) <= 6 && !i.equipped);
        const modal = $('evolutionModal'), list = $('evolutionList'), detail = $('evolutionDetail');
        if (!modal || !list || !detail) return toast('Giao diện Tiến hóa chưa tải đầy đủ.', true);
        modal.classList.remove('hidden');
        list.innerHTML = items.length ? items.map(i => `<div class="item equip-slot-card" onclick="showEvolution('${alchemyEsc(i.vp_key)}')"><div class="icon">${itemIcon(i.slot)}</div><h4>${alchemyEsc(i.ten)}</h4><span style="color:${i.do_tinh_khiet_mau || '#f4f4f4'}">${alchemyEsc(i.pham_cap_ten || '')} · ${alchemyEsc(i.do_tinh_khiet_ten || '')} ${Number(i.do_tinh_khiet || 0)}%</span><p>${statText(i)}</p></div>`).join('') : ttEmpty('Không có trang bị đã tháo để tiến hóa.', 'Chỉ trang bị đang nằm trong Giới Chỉ mới tiến hóa được. Hãy tháo trang bị ra trước.');
        detail.innerHTML = 'Chọn một trang bị để xem nguyên liệu lấy từ công thức Luyện Khí gốc.';
        if (focusKey) await showEvolution(focusKey);
    } catch (e) { toast(e.message, true) }
}
async function showEvolution(vpKey) {
    try {
        const x = await api('/api/evolution/' + encodeURIComponent(vpKey)); const d = $('evolutionDetail'); if (!d) return;
        if (x.max) { d.innerHTML = '<b>🌟 Vật phẩm đã đạt Cực phẩm 120%, không thể tiến hóa thêm.</b>'; return }
        const mats = (x.materials || []).map(m => `<li class="${Number(m.dang_co) < Number(m.so_luong) ? 'history-loss' : ''}">${alchemyEsc(m.ten)}: <b>${Number(m.dang_co).toLocaleString('vi-VN')}/${Number(m.so_luong).toLocaleString('vi-VN')}</b></li>`).join('');
        const enough = (x.materials || []).every(m => Number(m.dang_co) >= Number(m.so_luong));
        d.innerHTML = `<b>🌟 Tinh khiết ${Number(x.current)}% → ${Number(x.next)}%</b><p>Tỷ lệ thành công: <b>${Number(x.success_rate_percent || 0).toFixed(2)}%</b> · Thất bại mất nguyên liệu nhưng không giảm độ tinh khiết.</p><p>Không cần bản vẽ. Nguyên liệu = công thức Luyện Khí gốc ×${Number(x.he_so_nguyen_lieu || 1)}.</p><ul>${mats}</ul><div class="actions"><button class="gold" ${enough ? '' : 'disabled'} onclick="evolveFromForge('${alchemyEsc(vpKey)}')">🌟 Tiến hóa +10%</button></div>`;
    } catch (e) { toast(e.message, true) }
}
async function evolveFromForge(vpKey) {
    try { const r = await api('/api/evolution/' + encodeURIComponent(vpKey), { method: 'POST' }); toast(r.message); await loadInventory(); await openForgeEvolutionPanel(vpKey) }
    catch (e) { toast(e.message, true); await showEvolution(vpKey) }
}
async function renderCityEvolution() { await openForgeEvolutionPanel(); }

// ===== V9 Tiền tệ =====
async function openCurrencyPopup() {
    const modal = $('currencyModal'),
        list = $('currencyList');
    if (!modal || !list) return;
    modal.classList.remove('hidden');
    list.innerHTML = '<p class="muted">Đang tải tiền tệ...</p>';
    try {
        const r = await api('/api/tien-te');
        const rows = r.tien_te || [];
        list.innerHTML = rows.length ? rows.map((x, i) => `<div class="currency-row">
      <span class="currency-icon">
    <img src="${[
                '/static/assets/linh-thach.webp',
                '/static/assets/thanh-tinh.webp',
                '/static/assets/thanh-tinh-nguyen.webp',
                '/static/assets/nguyen-tinh.webp'
            ][i] || '/static/assets/tien-te.webp'}" alt="">
</span>
    <div><b>${alchemyEsc(x.ten)}</b></div><strong>${Number(x.so_luong || 0).toLocaleString('vi-VN')}</strong></div>`).join('') : '<p class="muted">Database chưa có loại tiền tệ nào.</p>'
    } catch (e) {
        list.innerHTML = `<p class="muted">${alchemyEsc(e.message)}</p>`
    }
}

function closeCurrencyPopup() {
    const x = $('currencyModal');
    if (x) x.classList.add('hidden')
}

// ===== Hiển thị trực tiếp Linh Căn / Thể Chất =====
const HERO_TRAITS_VISIBLE_KEY = 'tt_show_hero_traits';

function isHeroTraitsVisible() {
    try {
        const raw = localStorage.getItem(HERO_TRAITS_VISIBLE_KEY);
        return raw === null ? true : raw === '1';
    } catch (e) {
        return true;
    }
}

function syncHeroTraitsDisplay() {
    const visible = isHeroTraitsVisible();
    const body = $('heroTraitsBody');
    const toggle = $('heroTraitsToggle');
    const state = $('heroTraitsToggleState');
    if (body) body.classList.toggle('hidden', !visible);
    if (toggle) {
        toggle.classList.toggle('is-off', !visible);
        toggle.setAttribute('aria-expanded', visible ? 'true' : 'false');
        toggle.title = visible ? 'Bấm để ẩn Linh Căn và Thể Chất khỏi hồ sơ chính' : 'Bấm để hiện Linh Căn và Thể Chất trên hồ sơ chính';
    }
    if (state) state.textContent = visible ? 'Bật' : 'Tắt';
}

function toggleHeroTraitsDisplay() {
    const next = !isHeroTraitsVisible();
    try { localStorage.setItem(HERO_TRAITS_VISIBLE_KEY, next ? '1' : '0'); } catch (e) {}
    syncHeroTraitsDisplay();
}

// ===== V7 Thành Trì / Lịch sử / Sáng tạo Công Pháp =====
const __renderPlayerV7Base = renderPlayer;
renderPlayer = function () {
    __renderPlayerV7Base();
    const cityNav = $('cityNav');
    if (cityNav) cityNav.classList.toggle('hidden', !(player && player.is_safe_zone));
    const invLabels = document.querySelectorAll('[data-v7-inventory-label]');
    invLabels.forEach(x => x.textContent = 'Nhẫn Không Gian');
};

let __cityLocation = null;
async function loadCity() {
    try {
        const r = await api('/api/thanh');
        if (!r.is_safe_zone) {
            $('cityInfo').textContent = 'Bạn đang ở khu vực nguy hiểm. Chỉ có thể Vào thành tại map an toàn.';
            $('cityLocations').innerHTML = '';
            return
        }
        $('cityInfo').innerHTML = `🏯 Bạn đang ở <b>${alchemyEsc(r.thanh?.ten || player.ban_do_hien_tai)}</b>. Chọn một địa điểm để gặp NPC.`;
        $('cityLocations').innerHTML = (r.dia_diem || []).map(x => `<div class="city-card" onclick="openCityLocation(${x.id})"><b>${x.avatar || '🏮'} ${alchemyEsc(x.ten)}</b><span class="muted">${alchemyEsc(x.mo_ta || '')}</span></div>`).join('');
        $('cityNpcPanel').classList.add('hidden');
        $('shopTabs').innerHTML = '';
        $('shopGrid').innerHTML = '';
    } catch (e) {
        toast(e.message, true)
    }
}
async function openCityLocation(id) {
    try {
        const r = await api('/api/thanh/dia-diem/' + id);
        __cityLocation = r.location;
        window.__cityTabs = r.tabs || [];
        window.__cityMenu = r.menu || [];
        const p = $('cityNpcPanel');
        p.classList.remove('hidden');
        p.innerHTML = `<div class="npc-avatar">${r.location.avatar || '仙'}</div><div class="npc-dialog"><div class="npc-place">${alchemyEsc(r.location.ten)}</div><h3>${alchemyEsc(r.location.ten_npc)}</h3><p class="npc-greeting">“${alchemyEsc(r.location.loi_chao || '')}”</p><div id="cityNpcActions" class="npc-menu"></div></div>`;
        const act = $('cityNpcActions');
        const cityMenu = (r.menu || []).filter(m =>
            String(m.kieu || '') !== 'skill_create' &&
            String(m.key || '') !== 'sang_tao_cong_phap'
        );
        act.innerHTML = cityMenu.map(m => `<button class="npc-menu-btn" onclick="openCityNpcAction('${alchemyEsc(m.key)}','${alchemyEsc(m.kieu)}')"><span>${m.icon || '•'}</span><b>${alchemyEsc(m.ten)}</b></button>`).join('');
        $('shopTabs').innerHTML = '';
        $('shopGrid').innerHTML = '<div class="city-welcome">Hãy chọn một chức năng trong lời mời của NPC.</div>';
        p.scrollIntoView({
            behavior: 'smooth',
            block: 'start'
        });
    } catch (e) {
        toast(e.message, true)
    }
}

function cityTabsFor(menuKey) {
    return (window.__cityTabs || []).filter(t => String(t.menu_key || '') === String(menuKey))
}
async function openCityNpcAction(menuKey, kind) {
    if (!__cityLocation) return toast('Hãy chọn một địa điểm trong thành.', true);
    $('shopTabs').innerHTML = '';
    $('shopGrid').innerHTML = '';
    if (kind === 'shop') return openCityShopMenu(menuKey);
    if (kind === 'nt_exchange') return renderNguyenTinhExchange();
    if (kind === 'cho_den') return renderChoDen();
    if (kind === 'cho_den_ban') return renderChoDenBan();
    if (kind === 'ngan_hang') return renderNganHang();
    if (kind === 'cho_den_lich_su') return renderChoDenLichSu();
    if (kind === 'nt_shop') return renderNguyenTinhShop();
    if (kind === 'nt_vip') return renderNguyenTinhVip();
    if (kind === 'sell') return renderCitySell(menuKey);
    if (kind === 'enhance') return renderCityEnhance();
    if (kind === 'evolution') return renderCityEvolution();
    if (kind === 'forge') return openForging();
    toast('Chức năng này chưa được cấu hình.', true)
}

async function renderNguyenTinhExchange() {
    try {
        const r = await api('/api/nguyen-tinh/exchange');
        $('shopTabs').innerHTML = '<button class="ghost small" disabled>Quy đổi một chiều</button>';
        $('shopGrid').innerHTML = `<div class="item"><div class="icon">💱</div><h4>Nguyên Tinh → Linh Thạch</h4><p>1 Nguyên Tinh = <b>${Number(r.rate||1000).toLocaleString('vi-VN')} Linh Thạch</b>. Không thể đổi ngược Linh Thạch thành Nguyên Tinh.</p><p>Đang có: <b>${Number(r.nguyen_tinh||0).toLocaleString('vi-VN')} Nguyên Tinh</b></p><div class="actions"><input id="ntExchangeAmount" type="number" min="1" max="${Math.max(1,Number(r.nguyen_tinh||0))}" value="1" style="max-width:180px"><button class="gold" onclick="doNguyenTinhExchange()" ${Number(r.nguyen_tinh||0)<1?'disabled':''}>Quy đổi</button></div></div>`;
    } catch(e) { toast(e.message,true); }
}
async function doNguyenTinhExchange(){
    const amount=Number($('ntExchangeAmount')?.value||0); if(amount<1)return toast('Hãy nhập số Nguyên Tinh muốn đổi.',true);
    if(!(await ttConfirm({title:'Đổi Nguyên Tinh', message:`Đổi ${amount.toLocaleString('vi-VN')} Nguyên Tinh thành ${(amount*1000).toLocaleString('vi-VN')} Linh Thạch? Giao dịch không thể đảo ngược.`, confirmText:'Đổi'})))return;
    try{const r=await api('/api/nguyen-tinh/exchange',{method:'POST',body:JSON.stringify({amount})});toast(r.message);if(r.player){player=r.player;renderPlayer()}await renderNguyenTinhExchange()}catch(e){toast(e.message,true)}
}
async function renderNguyenTinhShop(){
    try{
        const r=await api('/api/nguyen-tinh/shop');
        $('shopTabs').innerHTML=`<button class="ghost small" disabled>💎 Nguyên Tinh · Có ${Number(r.balance||0).toLocaleString('vi-VN')}</button>`;
        const items=r.items||[];
        $('shopGrid').innerHTML=items.length?items.map(i=>`<div class="item"><div class="icon">💎</div><h4>${alchemyEsc(i.ten)}</h4><span>${alchemyEsc(i.pham_cap_ten||'')} · ${alchemyEsc(i.do_tinh_khiet_ten||'')} ${Number(i.do_tinh_khiet||0)}%</span><p>${alchemyEsc(i.mo_ta||'Vật phẩm đặc tuyển của Nguyên Tinh Thương Hội.')}</p><p>Tồn: <b>${Number(i.stock||0).toLocaleString('vi-VN')}</b></p><footer class="shop-footer"><b>${Number(i.price_nt||0).toLocaleString('vi-VN')} Nguyên Tinh</b><div class="actions"><input id="ntShopQty_${i.id}" type="number" min="1" max="${Number(i.stock||1)}" value="1" style="width:90px"><button class="gold small" onclick="buyNguyenTinhShop(${i.id})">Mua</button></div></footer></div>`).join(''):'<p class="muted">Admin chưa public vật phẩm nào trong Shop Nguyên Tinh.</p>';
    }catch(e){toast(e.message,true)}
}
async function buyNguyenTinhShop(id){const quantity=Number($(`ntShopQty_${id}`)?.value||1);try{const r=await api('/api/nguyen-tinh/shop/buy',{method:'POST',body:JSON.stringify({listing_id:id,quantity})});toast(r.message);if(r.player){player=r.player;renderPlayer()}await loadInventory();await renderNguyenTinhShop()}catch(e){toast(e.message,true)}}
function fmtVipRemain(sec){sec=Math.max(0,Number(sec||0));const d=Math.floor(sec/86400),h=Math.floor(sec%86400/3600);return `${d} ngày ${h} giờ`}
async function renderNguyenTinhVip(){
    try{const r=await api('/api/nguyen-tinh/vip');$('shopTabs').innerHTML=`<button class="ghost small" disabled>👑 VIP · Có ${Number(r.balance||0).toLocaleString('vi-VN')} Nguyên Tinh</button>`;const status=r.vip_active?`VIP hiện còn <b>${fmtVipRemain(r.vip_seconds_left)}</b>`:'Hiện chưa có VIP';$('shopGrid').innerHTML=`<div class="item"><div class="icon">👑</div><h4>Gia hạn VIP</h4><p>${status}. Các gói có thể mua không giới hạn số lần; thời gian được cộng dồn.</p></div>`+(r.packages||[]).map(p=>`<div class="item"><div class="icon">👑</div><h4>${alchemyEsc(p.name)}</h4><p>Nhận <b>${Number(p.days)} ngày VIP</b></p><footer class="shop-footer"><b>${Number(p.nguyen_tinh)} Nguyên Tinh</b><button class="gold small" onclick="buyNguyenTinhVip(${p.id})">Mua</button></footer></div>`).join('')}
    catch(e){toast(e.message,true)}
}
async function buyNguyenTinhVip(package_id){try{const r=await api('/api/nguyen-tinh/vip/buy',{method:'POST',body:JSON.stringify({package_id})});toast(r.message);if(r.player){player=r.player;renderPlayer()}await renderNguyenTinhVip()}catch(e){toast(e.message,true)}}

async function openCityShopMenu(menuKey) {
    const tabs = cityTabsFor(menuKey);
    const tabsEl = $('shopTabs');
    if (!tabs.length) {
        $('shopGrid').innerHTML = '<p class="muted">NPC hiện chưa có vật phẩm ở mục này.</p>';
        return
    }
    tabsEl.innerHTML = tabs.length > 1 ? tabs.map(t => `<button class="ghost small" onclick="loadCityShop(${t.id_tab_shop},'${alchemyEsc(menuKey)}')">${alchemyEsc(t.ten_tab_shop)}</button>`).join('') : '';
    await loadCityShop(tabs[0].id_tab_shop, menuKey)
}
function shopRecipeEffectOnly(desc){
    const text=String(desc||'').trim();
    const m=text.match(/Công dụng:\s*([^.]*)/i);
    return (m&&m[1]?m[1].trim():text.split(/Nguyên liệu:/i)[0].trim()) || 'Chưa có mô tả tác dụng.';
}

async function loadCityShop(tabId, menuKey = '') {
    try {
        __cityShopState = { tabId: Number(tabId), menuKey: String(menuKey || '') };
        const q = `/api/shop?tab_id=${Number(tabId)}&location_id=${Number(__cityLocation?.id || 0)}&menu_key=${encodeURIComponent(menuKey || '')}`;
        const r = await api(q), items = r.items || [];
        __shopItemsById = {}; items.forEach(i => __shopItemsById[String(i.shop_id)] = i);
        $('shopGrid').innerHTML = items.length ? items.map(i => {
            const desc = String(i.mo_ta || '').trim(); const can = !!i.can_buy;
            const descHtml = desc ? (Number(i.type)===14 ? `<details class="shop-description"><summary>📜 Xem tác dụng đan dược</summary><p>${alchemyEsc(shopRecipeEffectOnly(desc))}</p></details>` : `<p class="shop-description">${alchemyEsc(desc)}</p>`) : '';
            return `<div class="item"><div class="icon">${itemIcon(i.slot)}</div><h4>${alchemyEsc(i.ten)}</h4><span>${alchemyEsc(i.pham_cap_ten || '')} · ${alchemyEsc(i.slot || '')}</span>${optionLine(i)}${descHtml}<p class="shop-requirement ${can ? '' : 'history-loss'}">Cảnh giới để mua: <b>${alchemyEsc(i.required_realm_name || 'Thối Thể')}</b> · Tồn: <b>${Number(i.stock || 0).toLocaleString('vi-VN')}</b>${i.player_sold ? ' · <em>Hàng tu sĩ ký bán</em>' : ''}</p><footer class="shop-footer"><b>${Number(i.price).toLocaleString('vi-VN')} ${alchemyEsc(i.currency || 'Linh Thạch')}</b>${can ? `<button class="gold small" onclick="openShopQuantity(${i.shop_id})">Mua</button>` : `<button class="gold small" disabled>Chưa đủ cảnh giới</button>`}</footer></div>`;
        }).join('') : '<p class="muted">NPC hiện chưa có vật phẩm phù hợp.</p>';
    } catch (e) { toast(e.message, true) }
}

function citySellAllowed(menuKey, i) {
    if (menuKey === 'ban_cong_phap') return i.loai === 'sach_ky_nang';
    if (menuKey === 'ban_dan_duoc') return ['dan_duoc', 'dan_phuong', 'thao_duoc'].includes(i.loai);
    if (menuKey === 'ban_phap_bao') return ['vu_khi', 'dau_khoi', 'giap', 'ho_uyen', 'hai', 'phap_bao', 'ban_ve', 'lo_luyen_khi', 'tran_phap'].includes(i.loai);
    if (menuKey === 'ban_vat_pham') return !['tien_te'].includes(i.loai);
    return false
}
async function renderCitySell(menuKey) {
    try {
        const r = await api('/api/inventory');
        const items = (r.items || []).filter(i => citySellAllowed(menuKey, i));
        $('shopGrid').innerHTML = items.length ? items.map(i => { const safe = String(i.vp_key).replace(/[^a-zA-Z0-9_-]/g, ''); return `<div class="item"><div class="icon">${itemIcon(i.slot)}</div><h4>${alchemyEsc(i.ten)}</h4><span>${alchemyEsc(i.pham_cap_ten || '')} · ${alchemyEsc(i.slot || '')}</span>${optionLine(i)}<footer class="shop-footer"><span>Đang có x${Number(i.qty || 1).toLocaleString('vi-VN')}</span><div class="shop-buy-controls">${qtyInput('sellQty' + safe, i.qty || 1)}<button class="gold small" onclick="sellCityItem('${i.vp_key}','${menuKey}',${Number(i.qty || 1)})">Bán cho NPC</button></div></footer></div>`; }).join('') : '<p class="muted">Nhẫn Không Gian không có vật phẩm mà NPC này thu mua.</p>';
    } catch (e) {
        toast(e.message, true)
    }
}
async function sellCityItem(vpKey, menuKey, maxQty = 1) {
    try {
        const qid = 'sellQty' + String(vpKey).replace(/[^a-zA-Z0-9_-]/g, ''); const quantity = Math.max(1, Math.min(Number(maxQty || 1), Number($(qid)?.value || 1)));
        const r = await api('/api/thanh/ban', {
            method: 'POST',
            body: JSON.stringify({
                vp_key: vpKey,
                location_key: __cityLocation.key,
                quantity
            })
        });
        player = r.player;
        renderPlayer();
        toast(r.message);
        await renderCitySell(menuKey)
    } catch (e) {
        toast(e.message, true)
    }
}
async function renderCityEnhance() { await openForgeEnhancePanel(); }

async function loadBattleHistory() {
    try {
        const r = await api('/api/lich-su/lich-luyen');
        const box = $('battleHistoryList');
        box.innerHTML = (r.rows || []).length ? (r.rows || []).slice(0, 5).map(x => `<div class="rank history-row" onclick="loadBattleDetail('${alchemyEsc(x.battle_key)}')"><strong>${x.ket_qua === 'thang' ? '🏆' : x.ket_qua === 'thua' ? '💀' : '💨'}</strong><div><b>${alchemyEsc(x.quai_ten || 'Yêu thú')}</b><small>${alchemyEsc(x.map_ten || 'Không rõ map')} · ${x.so_luot} lượt · gây ${Number(x.tong_sat_thuong_gay_ra).toLocaleString('vi-VN')} ST</small></div><strong>${alchemyEsc(x.ket_qua)}</strong></div>`).join('') : ttEmpty('Chưa có lịch sử Lịch Luyện.', 'Các trận đánh yêu thú sẽ được ghi lại ở đây.', 'Mở Lịch Luyện', "openPage('fight')")
    } catch (e) {
        toast(e.message, true)
    }
}
async function loadBattleDetail(key) {
    try {
        const r = await api('/api/lich-su/giao-tranh/' + encodeURIComponent(key));
        $('battleHistoryDetail').textContent = (r.log || []).map(x => `Lượt ${x.luot}: ${x.noi_dung || x.hanh_dong}`).join('\n') || 'Không có log.'
    } catch (e) {
        toast(e.message, true)
    }
}

function historyTime(ts) { try { return new Date(Number(ts) * 1000).toLocaleString('vi-VN') } catch { return '' } }
async function loadHistoryTab(type = 'battle') {
    const list = $('battleHistoryList'), detail = $('battleHistoryDetail'); if (!list || !detail) return;
    detail.textContent = 'Chọn một mục lịch sử để xem chi tiết.';
    if (type === 'battle') return loadBattleHistory();
    try {
        if (type === 'raid') {
            const r = await api('/api/lich-su/dot-kich');
            list.innerHTML = (r.rows || []).length ? (r.rows || []).slice(0, 5).map(x => {
                const meRaid = x.vai_tro === 'dot_kich', win = x.ket_qua === 'thang';
                const title = meRaid ? 'Bạn đột kích ' + socialEsc(x.ten_bi_dot_kich) : socialEsc(x.ten_dot_kich) + ' đột kích bạn';
                const money = (x.tien_chuyen || []).map(v => `${Number(v.so_luong).toLocaleString('vi-VN')} ${socialEsc(v.ten)}`).join(', ');
                let desc = '';
                if (meRaid) desc = win ? `Nhận ${Number(x.exp_chuyen).toLocaleString('vi-VN')} EXP${money ? ' + ' + money : ''}` : `Mất ${Number(x.exp_chuyen).toLocaleString('vi-VN')} EXP`;
                else desc = win ? `Mất ${Number(x.exp_chuyen).toLocaleString('vi-VN')} EXP${money ? ' + ' + money : ''}` : `Nhận ${Number(x.exp_chuyen).toLocaleString('vi-VN')} EXP`;
                return `<div class="rank history-row"><strong>${win ? ICON_SWORD : '🛡️'}</strong><div><b>${title}</b><small class="${(!meRaid && win) || (meRaid && !win) ? 'history-loss' : 'history-gain'}">${desc} · ${historyTime(x.created_at)}</small></div><strong>${win ? 'thành công' : 'thất bại'}</strong></div>`;
            }).join('') : ttEmpty('Chưa có lịch sử đột kích.', 'Các lần đột kích động phủ sẽ được ghi lại ở đây.', 'Đột kích động phủ', "openPage('raid')");
        } else if (type === 'retreat') {
            const r = await api('/api/lich-su/be-quan');
            list.innerHTML = (r.rows || []).length ? (r.rows || []).slice(0, 5).map(x => `<div class="rank history-row"><strong>${Number(x.xuat_quan_som) ? '⚠️' : '🌙'}</strong><div><b>${Number(x.xuat_quan_som) ? 'Xuất Quan sớm' : 'Bế Quan hoàn tất'}</b><small>${socialEsc(x.mo_ta || '')} · ${historyTime(x.created_at)}</small></div><strong>${Number(x.exp_nhan || 0) > 0 ? '+' + Number(x.exp_nhan).toLocaleString('vi-VN') + ' EXP' : (Number(x.exp_bi_tru || 0) > 0 ? '-' + Number(x.exp_bi_tru).toLocaleString('vi-VN') + ' EXP' : '0 EXP')}</strong></div>`).join('') : ttEmpty('Chưa có lịch sử Bế Quan.', 'Bế Quan tại Động Phủ để tích lũy tu vi khi vắng mặt.', 'Mở Động Phủ', "openPage('cultivate')");
        } else if (type === 'craft') {
            const r = await api('/api/lich-su/che-tao');
            list.innerHTML = (r.rows || []).length ? (r.rows || []).slice(0, 5).map(x => { const ok = String(x.ket_qua || '').toUpperCase() === 'THANH_CONG'; const label = x.kind === 'luyen_dan' ? '🔥 Luyện Đan' : '🔨 Luyện Khí'; const item = ok ? `${socialEsc(x.item_ten || 'Thành phẩm')} x${Number(x.so_luong || 0).toLocaleString('vi-VN')}` : (x.kind === 'luyen_dan' ? 'Không thành đan' : 'Không thành khí'); const quality = [x.pham_cap_ten, x.tinh_khiet_ten].filter(Boolean).map(socialEsc).join(' · '); return `<div class="rank history-row"><strong>${ok ? '✅' : '❌'}</strong><div><b>${label}</b><small style="color:${x.tinh_khiet_mau || '#f4f4f4'}">${item}${quality ? ' · ' + quality : ''} · ${historyTime(x.created_at)}</small></div><strong>${ok ? 'thành công' : 'thất bại'}</strong></div>` }).join('') : ttEmpty('Chưa có lịch sử Luyện Đan/Luyện Khí.', 'Luyện Đan và Luyện Khí nằm trong Động Phủ.', 'Mở Động Phủ', "openPage('cultivate')");
            detail.textContent = 'Ghi lại thành phẩm, số lượng, phẩm cấp và độ tinh khiết của từng lần Luyện Đan/Luyện Khí.';
        } else if (type === 'resource') {
            const r = await api('/api/lich-su/san-vat');
            list.innerHTML = (r.rows || []).length ? (r.rows || []).slice(0, 5).map(x => `<div class="rank history-row"><strong>${x.loai === 'thao_duoc' ? '🌿' : '⛏️'}</strong><div><b>${socialEsc(x.map_ten || 'Khu Sản vật')}</b><small style="color:${x.tinh_khiet_mau || '#f4f4f4'}">Nhận ${Number(x.so_luong || 0).toLocaleString('vi-VN')} ${socialEsc(x.item_ten || 'Vật phẩm')} · ${socialEsc(x.tinh_khiet_ten || '')} ${Number(x.do_tinh_khiet || 0)}% · ${historyTime(x.created_at)}</small></div><strong>x${Number(x.so_luong || 0)}</strong></div>`).join('') : ttEmpty('Chưa có lịch sử tìm kiếm Sản vật.', 'Kết quả tìm kiếm Sản Vật sẽ được ghi lại ở đây.', 'Mở Sản Vật', "openPage('resources')");
            detail.textContent = 'Ghi lại nơi tìm kiếm, vật phẩm, số lượng và độ tinh khiết nhận được.';
        } else if (type === 'pvp') {
            const r = await api('/api/lich-su/doi-chien');
            list.innerHTML = (r.rows || []).length ? (r.rows || []).slice(0, 5).map(x => {
                const win = x.ket_qua === 'thang', rw = x.phan_thuong || {}, money = (rw.tien || []).map(v => `${Number(v.so_luong).toLocaleString('vi-VN')} ${socialEsc(v.ten)}`).join(', ');
                const opponent = Number(x.winner_id) === Number(player?.user_id) ? x.ten_thua : x.ten_thang;
                let reward = win ? (Number(rw.co_duyen || 0) > 0 ? `Cướp ${Number(rw.co_duyen).toLocaleString('vi-VN')} Cơ Duyên` : `Cướp ${Number(rw.exp_tu_vi || 0).toLocaleString('vi-VN')} EXP${money ? ' + ' + money : ''}`) : 'Không nhận chiến lợi phẩm';
                return `<div class="rank history-row"><strong>${win ? '🏆' : '💀'}</strong><div><b>${win ? 'Thắng' : 'Thua'} ${socialEsc(opponent || 'đối thủ')}</b><small>${reward} · ${Number(x.so_luot || 0)} lượt · ${historyTime(x.created_at)}</small></div><strong>${win ? 'thắng' : 'thua'}</strong></div>`;
            }).join('') : ttEmpty('Chưa có lịch sử Đối Chiến.', 'Ghép trận ở thẻ Tìm Đối Thủ Chiến Đấu trên trang Nhân Vật.');
        }
    } catch (e) { list.innerHTML = `<p class="muted">${socialEsc(e.message)}</p>` }
}

// Hệ thống Sáng tạo Công Pháp đã được loại bỏ.

const __openPageV7Base = openPage;
openPage = function (name) {
    __openPageV7Base(name);
    if (name === 'city') loadCity();
    if (name === 'history') loadHistoryTab('battle')
};

// V48: Nhẫn Không Gian + xem chi tiết + sử dụng + trang bị + bán cho NPC.
loadInventory = async function () {
    if (!token) return;
    try {
        const r = await api('/api/inventory');
        window.__inventoryItems = r.items || [];

        $('inventoryGrid').innerHTML = window.__inventoryItems.length ? window.__inventoryItems.map(i => {
            const equip = Number(i.type) >= 1 && Number(i.type) <= 6;
            const vpKey = String(i.vp_key ?? i.id ?? i.id_vp ?? '').replace(/'/g, "\\'");
            const detailKey = String(i.id ?? i.vp_key ?? i.id_vp ?? '').replace(/'/g, "\\'");

            let buttons = '';

            if (i.equipped) {
                buttons += `<button class="ghost small" onclick="event.stopPropagation();unequipItem('${String(i.type).replace(/'/g, "\\'")}')">Tháo</button>`;
            } else if (equip) {
                buttons += `<button class="blue small" onclick="event.stopPropagation();equip('${vpKey}')">Trang bị</button>`;
            }

            if (i.loai === 'dan_phuong' || i.loai === 'sach_ky_nang' || i.loai === 'trung_linh_thu' || i.is_pill || i.key === 'hoi_mau_dan') {
                buttons += `<button class="gold small" onclick="event.stopPropagation();useInventoryItem('${vpKey}')">Sử dụng</button>`;
            }

            if (__cityLocation) {
                buttons += `<button class="ghost small" onclick="event.stopPropagation();sellInventoryItem('${vpKey}')">Bán</button>`;
            }

            return `<div class="item inventory-clickable" onclick="openInventoryDetail('${detailKey}')">
                <div class="icon">${itemIcon(i.slot)}</div>
                <h4>${alchemyEsc(i.ten)}${i.enhance ? ' +' + Number(i.enhance) : ''}</h4>
                <span style="color:${i.do_tinh_khiet_mau || '#f4f4f4'}">${alchemyEsc(i.pham_cap_ten || 'Chưa có phẩm cấp')} · ${alchemyEsc(i.slot || '')} · ${alchemyEsc(i.do_tinh_khiet_ten || '')} ${Number(i.do_tinh_khiet || 0)}%</span>
                ${optionLine(i)}
                <p class="muted">${alchemyEsc(i.mo_ta || 'Bấm vào vật phẩm để xem chi tiết.')}</p>
                <footer><span>${i.equipped ? '✅ Đang mặc' : 'x' + Number(i.qty || 1)}</span><span>${buttons}</span></footer>
            </div>`;
        }).join('') : ttEmpty('Nhẫn Không Gian đang trống.', 'Vật phẩm rơi ra khi Lịch Luyện và đi Bí Cảnh.');
    } catch (e) {
        $('inventoryGrid').innerHTML = `<p class="muted">${alchemyEsc(e.message)}</p>`;
    }
};

async function useInventoryItem(vpKey) {
    try {
        const r = await api('/api/inventory/use', {
            method: 'POST',
            body: JSON.stringify({
                vp_key: vpKey
            })
        });
        player = r.player;
        renderPlayer();
        toast(r.message);
        loadInventory()
    } catch (e) {
        toast(e.message, true)
    }
}
async function sellInventoryItem(vpKey) {
    if (!__cityLocation) {
        toast('Hãy vào một địa điểm trong thành trước.', true);
        return
    }
    try {
        const r = await api('/api/thanh/ban', {
            method: 'POST',
            body: JSON.stringify({
                vp_key: vpKey,
                location_key: __cityLocation.key
            })
        });
        player = r.player;
        renderPlayer();
        toast(r.message);
        loadInventory()
    } catch (e) {
        toast(e.message, true)
    }
}
// ===== V12: Chat Thế Giới & Quan Hệ =====
const __openPageV12Base = openPage;
openPage = function (name) {
    __openPageV12Base(name);
    if (name === 'social') loadSocial(0);
    if (name === 'worldchat') { __worldChatLastId = 0; loadWorldChat(true); }
};

// V13: tài khoản và Đạo hiệu là hai bước độc lập.
// Hàm auth ở đầu file xử lý Tạo tài khoản/Đăng nhập; createCharacter() xử lý Đạo hiệu Unicode.

function socialEsc(v) { return alchemyEsc(String(v ?? '')); }
function genderText(v) { return Number(v) === 1 ? 'Nữ' : 'Nam'; }
function statusText(x) { return x.online ? '<span class="online-dot">● Online</span>' : '<span class="offline-dot">● Offline</span>'; }

async function loadSocial(loai = 0) {
    if (!token) return;
    window.__socialType = Number(loai);
    try {
        const r = await api('/api/social/list/' + loai);
        renderSocialRequests(r.requests || []);
        const box = $('socialList');
        box.innerHTML = (r.rows || []).length ? (r.rows || []).map(x => socialCard(x, loai, true)).join('') : '<p class="muted">Chưa có người nào trong mục này.</p>';
    } catch (e) { $('socialList').innerHTML = `<p class="muted">${socialEsc(e.message)}</p>`; }
}
function socialCard(x, loai, known) {
    let actions = '';
    if (known) {
        if (Number(loai) === 0 && player && Number(player.gioi_tinh) !== Number(x.gioi_tinh)) actions += `<button class="purple small" onclick="sendRelation(${x.user_id},1)">Kết Đạo Lữ</button>`;
        if (Number(loai) === 0 || Number(loai) === 1) actions += `<button class="blue small" onclick="openPrivateChat(${Number(x.user_id)},'${socialEsc(x.ten).replace(/'/g, '&#39;')}')">💬 Chat</button><button class="gold small" onclick="sendTradeRequest(${Number(x.user_id)},'${socialEsc(x.ten).replace(/'/g, '&#39;')}')">🤝 Giao dịch</button>`;
        const label = Number(loai) === 1 ? 'Hủy Đạo Lữ' : (Number(loai) === 2 ? 'Xóa Kẻ Thù' : 'Xóa Đạo Hữu');
        actions += `<button class="ghost small" onclick="removeRelation(${x.user_id},${Number(loai)},'${label}')">${label}</button>`;
    } else {
        if (x.quan_he == null) actions += `<button class="blue small" onclick="sendRelation(${x.user_id},0)">Kết Đạo Hữu</button><button class="red small" onclick="markEnemy(${x.user_id})">Kẻ Thù</button>`;
        if (Number(x.quan_he) === 0 && player && Number(player.gioi_tinh) !== Number(x.gioi_tinh)) actions += `<button class="purple small" onclick="sendRelation(${x.user_id},1)">Kết Đạo Lữ</button>`;
    }
    return `<div class="social-card"><div class="social-avatar">${Number(x.gioi_tinh) === 1 ? '🌸' : ICON_SWORD}</div><div><h4>${socialEsc(x.ten)}</h4><p>${statusText(x)} · ${genderText(x.gioi_tinh)}</p><p><b>Tu vi:</b> ${socialEsc(x.tu_vi_hien_thi)}</p><div class="actions">${actions}</div></div></div>`;
}
function renderSocialRequests(rows) {
    const box = $('socialRequests'); if (!box) return;
    box.innerHTML = rows.length ? `<h3 class="sub-title">Yêu cầu đang chờ</h3>` + rows.map(x => `<div class="request-row"><span><b>${socialEsc(x.ten)}</b> muốn ${Number(x.loai_quan_he) === 1 ? 'kết Đạo Lữ' : 'kết Đạo Hữu'}.</span><span><button class="blue small" onclick="acceptRelation(${x.id})">Chấp nhận</button><button class="ghost small" onclick="rejectRelation(${x.id})">Từ chối</button></span></div>`).join('') : '';
}
async function searchSocial() {
    const q = $('socialSearchInput').value.trim(); if (!q) return toast('Hãy nhập đạo hiệu cần tìm.', true);
    try { const r = await api('/api/social/search?q=' + encodeURIComponent(q)); $('socialList').innerHTML = (r.rows || []).length ? r.rows.map(x => socialCard(x, x.quan_he ?? -1, false)).join('') : '<p class="muted">Không tìm thấy người chơi.</p>'; } catch (e) { toast(e.message, true) }
}
async function sendRelation(id, type) { try { const r = await api('/api/social/request', { method: 'POST', body: JSON.stringify({ target_id: id, loai_quan_he: type }) }); toast(r.message) } catch (e) { toast(e.message, true) } }
async function acceptRelation(id) { try { const r = await api('/api/social/accept', { method: 'POST', body: JSON.stringify({ request_id: id }) }); toast(r.message); player = await api('/api/me'); renderPlayer(); loadSocial(window.__socialType || 0) } catch (e) { toast(e.message, true) } }
async function rejectRelation(id) { try { const r = await api('/api/social/reject', { method: 'POST', body: JSON.stringify({ request_id: id }) }); toast(r.message); loadSocial(window.__socialType || 0) } catch (e) { toast(e.message, true) } }
async function markEnemy(id) { try { const r = await api('/api/social/enemy', { method: 'POST', body: JSON.stringify({ target_id: id }) }); toast(r.message); loadSocial(2) } catch (e) { toast(e.message, true) } }
async function removeRelation(id, type, label) { if (!(await ttConfirm({title:`${label}?`, message:'Mối quan hệ này sẽ bị xóa khỏi danh sách của bạn.', confirmText:label, danger:true}))) return; try { const r = await api('/api/social/remove', { method: 'POST', body: JSON.stringify({ target_id: Number(id), loai_quan_he: Number(type) }) }); toast(r.message); player = await api('/api/me'); renderPlayer(); loadSocial(window.__socialType || 0) } catch (e) { toast(e.message, true) } }


async function loadTitles() {
    if (!token) return;
    try {
        const r = await api('/api/titles?_=' + Date.now());
        const list = $('titleEquipList'), sum = $('titleEquipSummary');
        if (sum) sum.innerHTML = r.equipped ? `Đang trang bị: <b style="color:${r.equipped.mau || '#e8ca8e'}">${socialEsc(r.equipped.ten)}</b>` : 'Chưa trang bị danh hiệu.';
        if (!list) return;
        const rows = r.rows || [];
        list.innerHTML = `<button class="ghost title-choice ${!r.equipped_key ? 'active' : ''}" onclick="equipTitle('')"><span>∅</span><b>Không dùng danh hiệu</b><small>Ẩn danh hiệu khỏi hồ sơ và chat.</small></button>` +
            rows.map(x => `<button class="ghost title-choice ${r.equipped_key === x.key ? 'active' : ''}" onclick="equipTitle('${socialEsc(x.key)}')" style="--title-color:${socialEsc(x.mau || '#e8ca8e')}"><span>${socialEsc(x.icon || '✦')}</span><b>${socialEsc(x.ten)}</b><small>${socialEsc(x.mo_ta || '')}</small></button>`).join('');
    } catch (e) { toast(e.message, true) }
}
async function equipTitle(key) {
    try {
        const r = await api('/api/titles/equip', { method: 'POST', body: JSON.stringify({ key }) });
        if (r.player) { player = r.player; renderPlayer() }
        toast(r.message); await loadTitles();
    } catch (e) { toast(e.message, true) }
}

let __worldChatLastId = 0;
let __worldChatLoading = false;
function worldChatRow(x) {
    return `<div class="chat-line" data-chat-id="${Number(x.id) || 0}"><b>${x.danh_hieu ? `<em class="chat-title" style="--chat-title-color:${socialEsc(x.danh_hieu.mau || '#e8ca8e')}">[${socialEsc(x.danh_hieu.ten)}]</em> ` : ''}${socialEsc(x.ten)}</b><span>${socialEsc(x.noi_dung)}</span><small>${new Date(Number(x.created_at) * 1000).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}</small></div>`;
}
async function loadWorldChat(reset = false) {
    if (!token || __worldChatLoading) return;
    __worldChatLoading = true;
    try {
        const after = reset ? 0 : __worldChatLastId;
        // cache-buster để trình duyệt/proxy không trả lại danh sách chat cũ.
        const r = await api('/api/chat/world?after_id=' + after + '&_=' + Date.now());
        const box = $('worldChatList'); if (!box) return;
        const rows = r.rows || [];
        if (reset) {
            box.innerHTML = rows.length ? rows.map(worldChatRow).join('') : '<p class="muted" id="worldChatEmpty">Chưa có ai lên tiếng.</p>';
        } else if (rows.length) {
            $('worldChatEmpty')?.remove();
            box.insertAdjacentHTML('beforeend', rows.map(worldChatRow).join(''));
            while (box.querySelectorAll('.chat-line').length > 100) box.querySelector('.chat-line')?.remove();
        }
        if (rows.length) __worldChatLastId = Math.max(__worldChatLastId, ...rows.map(x => Number(x.id) || 0));
        if (Number(r.latest_id) > __worldChatLastId) __worldChatLastId = Number(r.latest_id);
        if (rows.length || reset) box.scrollTop = box.scrollHeight;
    } catch (e) { if (reset) toast(e.message, true); }
    finally { __worldChatLoading = false; }
}
async function sendWorldChat() {
    const inp = $('worldChatInput'), txt = inp.value.trim(); if (!txt) return;
    try {
        const r = await api('/api/chat/world', { method: 'POST', body: JSON.stringify({ noi_dung: txt }) });
        inp.value = '';
        // Đồng bộ ngay cho người gửi; người khác nhận push qua WebSocket, polling chỉ là fallback.
        await loadWorldChat(false);
    } catch (e) { toast(e.message, true) }
}
setInterval(() => {
    if (!realtimeConnected() && !document.hidden && token && $('page-worldchat')?.classList.contains('active')) loadWorldChat(false);
}, 3000);

let __raidNotifyBusy = false;
async function pollRaidNotifications(force = false) {
    if (!token || document.hidden || __raidNotifyBusy || (realtimeConnected() && !force)) return; __raidNotifyBusy = true;
    try { const r = await api('/api/dot-kich/thong-bao?_=' + Date.now()); for (const n of (r.rows || [])) toast(n.message, true); }
    catch (e) { } finally { __raidNotifyBusy = false; }
}
setInterval(pollRaidNotifications, 15000);
setTimeout(pollRaidNotifications, 1200);

// ===== V14: Đột kích động phủ =====
const __openPageV14Base = openPage;
openPage = function (name) {
    __openPageV14Base(name);
    if (name === 'raid') loadRaidTargets();
};
function raidCard(x) {
    const mins = Math.max(0, Math.ceil((Number(x.retreat_remaining) || 0) / 60));
    return `<div class="social-card"><div class="social-avatar">🏚️</div><div><h4>${socialEsc(x.ten)}</h4><p>🌙 Đang Bế Quan · còn khoảng ${mins} phút</p><p><b>Tu vi:</b> ${socialEsc(x.tu_vi)}</p><div class="actions"><button class="red small" onclick="showRaidConfirm(${Number(x.user_id)},'${socialEsc(x.ten).replace(/'/g, '&#39;')}')">Đột kích động phủ</button></div></div></div>`;
}
async function loadRaidTargets() {
    const box = $('raidTargetList'); if (!box) return;
    box.innerHTML = '<p class="muted">Đang dò tìm khí tức Bế Quan...</p>';
    try {
        const r = await api('/api/dot-kich-dong-phu?_=' + Date.now());
        const d=r.daily||{}; const sh=r.shield||{}; const shieldLine=sh.active?`<br><b>Động phủ của bạn đang có khiên bảo hộ</b>, còn ${Math.max(1,Math.ceil(Number(sh.remaining||0)/60))} phút.`:(sh.every?`<br>Động phủ của bạn đã bị đột kích ${Number(sh.count||0)}/${Number(sh.every)} lần; đủ ${Number(sh.every)} lần sẽ nhận khiên bảo hộ.`:''); const head=`<p class="muted"><b>Lượt Đột Kích hôm nay:</b> ${Number(d.used||0)}/${Number(d.limit||10)} · còn ${Number(d.remaining??10)} lượt${shieldLine}</p>`;
        box.innerHTML = head + ((r.rows || []).length ? (r.rows || []).map(raidCard).join('') : '<p class="muted">Hiện chưa dò thấy tu sĩ nào đang Bế Quan.</p>');
    } catch (e) { box.innerHTML = `<p class="muted">${socialEsc(e.message)}</p>` }
}
function showRaidConfirm(id, name) {
    const box = $('raidResult'); if (!box) return;
    box.innerHTML = `<b>${socialEsc(name)}</b> đang Bế Quan.<br><br><button class="red" onclick="raidRetreater(${Number(id)})">${ICON_SWORD} Xác nhận Đột kích động phủ</button>`;
    box.scrollIntoView({ behavior: 'smooth', block: 'center' });
}
async function raidRetreater(id) {
    try {
        const r = await api('/api/dot-kich-dong-phu', { method: 'POST', body: JSON.stringify({ target_id: Number(id) }) });
        if (r.player) { player = r.player; renderPlayer(); }
        const money = (r.tien_chuyen || []).map(x => `${Number(x.so_luong).toLocaleString('vi-VN')} ${socialEsc(x.ten)}`).join(', ');
        $('raidResult').innerHTML = `<b>${r.ket_qua === 'thang' ? '✅ Đột kích thành công' : '❌ Đột kích thất bại'}</b><br>${socialEsc(r.message)}${money ? `<br>Tiền nhận được: ${money}` : ''}<br>${ICON_SWORD} Hai người đã được đưa vào mục Kẻ Thù.`;
        showRaidResult(r);
        await loadRaidTargets();
    } catch (e) { toast(e.message, true); $('raidResult').textContent = e.message; }
}


// ===== V17: Tìm đối thủ chiến đấu / PvP theo lượt =====
let __pvpSearchStartedAt = 0, __pvpLastBattleKey = '', __pvpBusy = false, __pvpDeadline = 0, __pvpLastLogCount = 0, __pvpFinishNotifiedKey = '', __pvpPendingMyAnim = '';
function pvpShowSearch(startedAt) {
    __pvpSearchStartedAt = Number(startedAt) || Math.floor(Date.now() / 1000);
    $('pvpSearchModal')?.classList.remove('hidden'); $('pvpBattleModal')?.classList.add('hidden');
}
function pvpFormatTime(sec) { sec = Math.max(0, Math.floor(sec)); return String(Math.floor(sec / 60)).padStart(2, '0') + ':' + String(sec % 60).padStart(2, '0') }
function pvpRewardText(r) {
    if (!r) return '';
    if (Number(r.co_duyen || 0) > 0) return `🏮 Cướp toàn bộ ${Number(r.co_duyen).toLocaleString('vi-VN')} Cơ Duyên của đối phương.`;
    const m = (r.tien || []).map(x => `${Number(x.so_luong).toLocaleString('vi-VN')} ${socialEsc(x.ten)}`).join(', ');
    return `📈 Cướp ${Number(r.exp_tu_vi || 0).toLocaleString('vi-VN')} EXP tu vi${m ? ` và ${m}` : ''}.`;
}
async function startPvpSearch() {
    try {
        const r = await api('/api/pvp/search', { method: 'POST' });
        if (r.status === 'matched' && r.battle) renderPvpBattle(r.battle); else pvpShowSearch(r.started_at);
    } catch (e) { toast(e.message, true) }
}
async function cancelPvpSearch() {
    try { await api('/api/pvp/cancel', { method: 'POST' }) } catch (e) { }
    $('pvpSearchModal')?.classList.add('hidden'); __pvpSearchStartedAt = 0;
}
async function closePvpBattle() { const key = __pvpLastBattleKey; $('pvpBattleModal')?.classList.add('hidden'); __pvpLastBattleKey = ''; __pvpLastLogCount = 0; if (key) { try { await api('/api/pvp/result-seen', { method: 'POST', body: JSON.stringify({ key }) }) } catch (e) { } } }
function renderPvpBattle(b) {
    if (!b) return;
    if (b.battle_key && b.battle_key !== __pvpLastBattleKey) __pvpLastLogCount = 0;
    __pvpLastBattleKey = b.battle_key || __pvpLastBattleKey; __pvpDeadline = Number(b.deadline || 0);
    $('pvpSearchModal')?.classList.add('hidden'); $('pvpBattleModal')?.classList.remove('hidden'); $('pvpCloseTop')?.classList.add('hidden');

    // PvP: bên trái = bản thân, bên phải = đối thủ; mỗi bên lấy đúng giới tính.
    const myGender = Number(b.me?.gioi_tinh ?? b.me?.gender ?? player?.gioi_tinh ?? player?.gender ?? 0);
    const enemyGender = Number(b.opponent?.gioi_tinh ?? b.opponent?.gender ?? 0);
    setBattleChibiGender('pvpMyChibi', myGender, 'idle');
    setBattleChibiGender('pvpEnemyChibi', enemyGender, 'idle');

    $('pvpMyName').textContent = b.me?.ten || 'Bạn'; $('pvpEnemyName').textContent = b.opponent?.ten || 'Đối thủ';
    $('pvpMyHp').textContent = `HP ${Number(b.me?.hp || 0).toLocaleString('vi-VN')} / ${Number(b.me?.hp_max || 0).toLocaleString('vi-VN')}`;
    $('pvpEnemyHp').textContent = `HP ${Number(b.opponent?.hp || 0).toLocaleString('vi-VN')} / ${Number(b.opponent?.hp_max || 0).toLocaleString('vi-VN')}`;
    $('pvpMyEnergy').textContent = `Nội năng ${Number(b.me?.noi_nang || 0).toLocaleString('vi-VN')} / ${Number(b.me?.noi_nang_max || 0).toLocaleString('vi-VN')}`;
    $('pvpTurnLabel').textContent = `Lượt ${Number(b.turn_no || 1)}`; $('pvpFirstReason').textContent = b.first_reason || '';
    const rawLogs = (b.logs || []);
    if (rawLogs.length > __pvpLastLogCount) {
        const last = rawLogs[rawLogs.length - 1] || {};
        const src = Number(last.nguon || 0);
        if (src) {
            const isMe = src === Number(player?.user_id);
            const text = String(last.noi_dung || last.hanh_dong || '').toLowerCase();
            let state = isMe && __pvpPendingMyAnim ? __pvpPendingMyAnim : (/kỹ năng|ky nang|skill|chiêu|chieu/.test(text) ? 'skill' : 'attack');
            playBattleChibi(isMe ? 'pvpMyChibi' : 'pvpEnemyChibi', state, state === 'skill' ? 700 : 520);
            if (isMe) __pvpPendingMyAnim = '';
        }
    }
    __pvpLastLogCount = rawLogs.length;
    const logs = rawLogs.map(x => x.noi_dung || x.hanh_dong).filter(Boolean); $('pvpLog').textContent = logs.join('\n'); $('pvpLog').scrollTop = $('pvpLog').scrollHeight;
    const active = b.status === 'active', my = !!b.my_turn;
    $('pvpTurnStatus').textContent = active ? (my ? `Đến lượt bạn · Quá giờ ${Number(b.my_timeouts || 0)}/3` : `Đang chờ đối thủ · Đối thủ quá giờ ${Number(b.opponent_timeouts || 0)}/3`) : (Number(b.winner_id) === Number(player?.user_id) ? '🏆 Bạn chiến thắng' : '💀 Bạn thất bại');
    $('pvpCloseTop')?.classList.toggle('hidden', active);
    for (const bt of $('pvpActions')?.querySelectorAll('button') || []) bt.disabled = !active || !my;
    if (!active) {
        closePvpPicker();
        const won = Number(b.winner_id) === Number(player?.user_id); const extra = won ? pvpRewardText(b.reward) : 'Bạn đã thua trận. Đối phương đã nhận chiến lợi phẩm.';
        $('pvpLog').insertAdjacentHTML('beforeend', `<div class="pvp-finished"><br>${won ? '🏆 CHIẾN THẮNG' : '💀 BẠN ĐÃ THUA'}<br>${extra}</div>`);
        const finishKey = String(b.battle_key || '') + ':' + String(b.winner_id || 0);
        if (finishKey && finishKey !== __pvpFinishNotifiedKey) { __pvpFinishNotifiedKey = finishKey; showPvpResult(b,won); }
    }
}
async function pollPvp() {
    if (!token || __pvpBusy) return; __pvpBusy = true;
    try {
        const r = await api('/api/pvp/status?_=' + Date.now());
        if (r.status === 'searching') pvpShowSearch(r.started_at);
        else if ((r.status === 'matched' || r.status === 'finished') && r.battle) renderPvpBattle(r.battle);
    } catch (e) { } finally { __pvpBusy = false }
}
async function pvpNormal() {
    try { __pvpPendingMyAnim = 'attack'; const r = await api('/api/pvp/normal', { method: 'POST' }); if (r.battle) renderPvpBattle(r.battle) } catch (e) { __pvpPendingMyAnim = ''; toast(e.message, true) }
}
async function openPvpSkills() {
    try {
        if ($('pvpPickerTitle')) $('pvpPickerTitle').textContent = 'Kỹ năng';
        const r = await api('/api/pvp/skills'); const g = $('pvpPickerGrid');
        g.innerHTML = (r.skills || []).length ? r.skills.map(x => `<div class="item"><h4>${socialEsc(x.ten)}</h4><p>⚡ ${Number(x.noinang)} nội năng · ⏳ ${Number(x.cooldown_left || 0) > 0 ? Number(x.cooldown_left) + ' lượt còn lại' : Number(x.hoi_chieu) + ' lượt hồi'}</p><footer><span>${x.usable ? 'Sẵn sàng' : 'Chưa thể dùng'}</span><button class="purple small" ${x.usable ? '' : 'disabled'} onclick="pvpSkill('${String(x.key).replace(/'/g, "\\'")}')">Dùng</button></footer></div>`).join('') : '<p class="muted">Không có kỹ năng chủ động có thể dùng.</p>';
        $('pvpPicker')?.classList.remove('hidden');
    } catch (e) { toast(e.message, true) }
}
async function openPvpBag() {
    try {
        if ($('pvpPickerTitle')) $('pvpPickerTitle').textContent = 'Nhẫn Không Gian';
        const r = await api('/api/pvp/items?_=' + Date.now()), g = $('pvpPickerGrid'), items = r.items || [];
        g.innerHTML = items.length ? items.map(x => `<div class="item"><h4>${socialEsc(x.ten)}</h4><p>${socialEsc(x.mo_ta || 'Vật phẩm chiến đấu')} · x${Number(x.qty || 0)}</p><footer><span>${x.percent ? Math.round(Number(x.percent) * 100) + '%' : ''}${x.fixed ? ` +${Number(x.fixed).toLocaleString('vi-VN')}` : ''}</span><button class="blue small" onclick="pvpUseItem('${String(x.key).replace(/'/g, "\\'")}')">Sử dụng</button></footer></div>`).join('') : '<p class="muted">Nhẫn Không Gian không có đan dược/vật phẩm nào được phép dùng trong Đối Chiến.</p>';
        $('pvpPicker')?.classList.remove('hidden');
    } catch (e) { toast(e.message, true) }
}
function closePvpPicker() { $('pvpPicker')?.classList.add('hidden') }
async function pvpUseItem(key) { try { const r = await api('/api/pvp/item', { method: 'POST', body: JSON.stringify({ key }) }); closePvpPicker(); if (r.battle) renderPvpBattle(r.battle) } catch (e) { toast(e.message, true) } }
async function pvpSkill(key) { try { __pvpPendingMyAnim = 'skill'; const r = await api('/api/pvp/skill', { method: 'POST', body: JSON.stringify({ key }) }); closePvpPicker(); if (r.battle) renderPvpBattle(r.battle) } catch (e) { __pvpPendingMyAnim = ''; toast(e.message, true) } }
setInterval(() => {
    const searching = !!(__pvpSearchStartedAt && $('pvpSearchModal') && !$('pvpSearchModal').classList.contains('hidden'));
    const bm = $('pvpBattleModal');
    const battling = !!(bm && !bm.classList.contains('hidden'));
    if (searching) $('pvpSearchTime').textContent = pvpFormatTime(Date.now() / 1000 - __pvpSearchStartedAt);
    if (!document.hidden && token && (searching || battling)) pollPvp();
    if (battling) { const left = Math.max(0, Math.ceil(__pvpDeadline - Date.now() / 1000)); if ($('pvpTurnClock')) $('pvpTurnClock').textContent = left + 's'; }
}, 1000);

// ===== V23: Bí Cảnh chiến đấu theo lượt, khóa màn hình =====
let __dungeonLocked = false;
function dungeonFmt(n) { return Number(n || 0).toLocaleString('vi-VN') }
function playDungeonSword(state = 'attack') { playBattleChibi('dungeonPlayerAvatar', state, state === 'skill' ? 700 : 520) }
function closeDungeonPicker() { $('dungeonPicker')?.classList.add('hidden') }
function renderDungeonBuffModal(options) {
    const el = $('dungeonModalBuffChoice'); if (!el) return;
    if (!options?.length) { el.classList.add('hidden'); el.innerHTML = ''; return }
    const group = { cong: ICON_SWORD + ' Công', thu: '🛡️ Thủ', dac_biet: '☯️ Đặc Biệt' };
    el.classList.remove('hidden');
    el.innerHTML = `<b>🌟 Chọn một Bí Cảnh Truyền Thừa trước khi đi tiếp</b><div class="dungeon-buff-options">${options.map(o => `<button class="ghost dungeon-buff-btn" onclick="chooseDungeonBuff('${String(o.key).replace(/'/g, "\\'")}')"><b>[${group[o.nhom] || o.nhom}] ${socialEsc(o.ten)}</b><br><small>${socialEsc(o.mo_ta || '')}</small></button>`).join('')}</div>`;
}
function renderDungeonCombat(r) {
    if (!r) return; const st = r.state || {}, active = Number(st.tang || 0) > 0;
    __dungeonLocked = active; document.body.classList.toggle('dungeon-modal-open', active);
    $('dungeonBattleModal')?.classList.toggle('hidden', !active);
    if (!active) return;
    const s = r.stats || {}, m = r.monster || {};
    $('dungeonBattleFloor').textContent = `Tầng ${Number(st.tang || 1)}/${Number(r.max_floor || 1)} · Huyễn thú ${Number(st.quai || 1)}/${Number(r.enemies_per_floor || 1)}`;
    $('dungeonPlayerName').textContent = player?.name || 'Đạo Hữu';
    $('dungeonPlayerHp').textContent = `HP ${dungeonFmt(st.player_hp)} / ${dungeonFmt(s.hp_max)}`;
    $('dungeonPlayerEnergy').textContent = `Nội năng ${dungeonFmt(s.noi_nang)} / ${dungeonFmt(s.noi_nang_max)}`;
    $('dungeonMonsterName').textContent = m.ten || 'Đang chờ truyền thừa';
    $('dungeonMonsterHp').textContent = m.hp_max ? `HP ${dungeonFmt(m.hp)} / ${dungeonFmt(m.hp_max)} · SPD ${dungeonFmt(m.speed)}` : 'Chưa có đối thủ';
    $('dungeonTurnLabel').textContent = r.cho_di_tiep ? '🌟 Hãy chọn Truyền Thừa để tiếp tục' : `Lượt ${Number(r.turn || 1)}`;
    const crit = Math.round(Number(s.ti_le_bao_kich || 0) * 1000) / 10, cdmg = Math.round(Number(s.sat_thuong_bao_kich || 1) * 100);
    const buff = (r.active_buffs || []).map(x => x.ten).join(', ') || 'Chưa có';
    $('dungeonBattleStats').innerHTML = [
        [ICON_SWORD + ' ATK', dungeonFmt(s.atk)], ['🛡️ DEF', dungeonFmt(s.def)], ['❤️ HP tối đa', dungeonFmt(s.hp_max)], ['💠 Nội năng', `${dungeonFmt(s.noi_nang)}/${dungeonFmt(s.noi_nang_max)}`], ['💨 SPD', dungeonFmt(s.toc_do)], ['🎯 Bạo kích', crit + '%'], ['💥 ST bạo kích', cdmg + '%'], ['🍀 May mắn', dungeonFmt(s.may_man)], ['☯️ Tu vi', socialEsc(s.canh_gioi || '')], [ICON_SWORD + ' Buff ATK', `+${Number(s.buff_atk_percent || 0)}%`], ['❤️ Buff HP', `+${Number(s.buff_hp_percent || 0)}%`], ['🌟 Truyền thừa', socialEsc(buff)]
    ].map(x => `<div class="dungeon-stat"><small>${x[0]}</small><b>${x[1]}</b></div>`).join('');
    $('dungeonBattleActions')?.classList.toggle('hidden', !!r.cho_di_tiep);
    renderDungeonBuffModal(r.cho_di_tiep ? r.buff_options : []);
    const logs = (r.logs || []); if (logs.length) { $('dungeonBattleLog').textContent = logs.join('\n'); $('dungeonBattleLog').scrollTop = $('dungeonBattleLog').scrollHeight }
}

let __dungeonLoadRetrying = false;
loadDungeon = async function () {
    if (!token) return;
    try {
        const r = await api('/api/dungeon?_=' + Date.now()), st = r.state || {}, q = r.status || {};
        const active = Number(st.tang || 0) > 0;

        $('dungeonInfo').innerHTML = active
            ? `<b>Đang ở tầng ${st.tang}/${r.max_floor}</b> · Huyễn thú ${st.quai}/${r.enemies_per_floor}<br>🔒 Phiên Bí Cảnh đang khóa. Chỉ có thể tiếp tục chiến đấu hoặc Rời Bí Cảnh.`
            : `<b>Bí Cảnh chưa bắt đầu</b><br>🎟️ Lượt còn hôm nay: ${q.luot_con_lai || 0} · Tối đa ${r.max_floor} tầng.`;

        $('dungeonStartBtn')?.toggleAttribute('disabled', active);
        _renderDungeonBuffChoice(null);
        renderDungeonCombat(r);

        // Khi reload/đổi thiết bị giữa một phiên đang chạy, luôn khôi phục modal.
        if (active) {
            __dungeonLocked = true;
            document.body.classList.add('dungeon-modal-open');
            $('dungeonBattleModal')?.classList.remove('hidden');
        }

        __dungeonLoadRetrying = false;
    } catch (e) {
        const msg = String(e?.message || e || '');
        if ($('dungeonInfo')) $('dungeonInfo').textContent = msg;

        // V88 fallback: nếu backend vừa đồng bộ state, retry đúng 1 lần.
        if (!__dungeonLoadRetrying && msg.includes('Đang ở trong Bí Cảnh')) {
            __dungeonLoadRetrying = true;
            setTimeout(() => loadDungeon(), 250);
        }
    }
};
startDungeon = async function () {
    try { const r = await api('/api/dungeon/start', { method: 'POST' }); toast(r.message); renderDungeonCombat(r.dungeon); if ($('dungeonLog')) $('dungeonLog').textContent = r.message } catch (e) { toast(e.message, true) }
};
async function dungeonApplyAction(req, animate = true) {
    try { if (animate) playDungeonSword(); const r = await req; if (r.log?.length && !r.result?.message) toast(r.log.join('  '), false, { combat: true }); renderDungeonCombat(r.dungeon); refreshDungeonPillBuffs(); if (r.result?.message) showDungeonResult(r); if (r.result?.ended) { __dungeonLocked = false; document.body.classList.remove('dungeon-modal-open'); $('dungeonBattleModal')?.classList.add('hidden'); await refresh(); await loadDungeon() } } catch (e) { toast(e.message, true) }
}
async function dungeonNormal() { return dungeonApplyAction(api('/api/dungeon/normal', { method: 'POST' }), true) }
fightDungeon = dungeonNormal;
async function openDungeonSkills() {
    try {
        const r = await api('/api/dungeon/skills');
        $('dungeonPickerTitle').textContent = 'Kỹ năng chủ động';
        $('dungeonPickerGrid').innerHTML = (r.skills || []).length ? r.skills.map(x => `<div class="item skill-combat-card ${x.cooldown_left > 0 ? 'skill-cooldown' : ''}"><h4>${socialEsc(x.ten)}</h4><p><b>${skillTypeName(x.kha_nang)}</b> · Dùng ${skillStatName(x.chi_so)} × ${Number(x.thong_so)}<br>⚡ ${dungeonFmt(x.noi_nang)} Nội năng · ${x.cooldown_left > 0 ? '⏳ ' + x.cooldown_left + ' lượt' : 'Sẵn sàng'}<br><span class="muted">${richSkillDescription(x.mo_ta)}</span></p><footer><button class="purple small" ${x.usable ? '' : 'disabled'} onclick="dungeonSkill('${String(x.key).replace(/'/g, "\\'")}')">Dùng</button></footer></div>`).join('') : '<p class="muted">Không có kỹ năng chủ động đã trang bị.</p>';
        $('dungeonPicker')?.classList.remove('hidden');
    } catch (e) { toast(e.message, true) }
}
async function dungeonSkill(key) {
    closeDungeonPicker();
    try {
        const r = await api('/api/dungeon/skill', { method: 'POST', body: JSON.stringify({ key }) });
        playDungeonSword('skill');
        if (r.log?.length) toast(r.log.join('  '), false, { combat: true });
        renderDungeonCombat(r.dungeon);
        if (r.result?.message) showDungeonResult(r);
        if (r.result?.ended) { __dungeonLocked = false; document.body.classList.remove('dungeon-modal-open'); $('dungeonBattleModal')?.classList.add('hidden'); await refresh(); await loadDungeon() }
    } catch (e) { toast('Không thể thi triển kỹ năng: ' + e.message, true) }
}
async function openDungeonBag() {
    try { const r = await api('/api/dungeon/items'); $('dungeonPickerTitle').textContent = 'Nhẫn Không Gian'; $('dungeonPickerGrid').innerHTML = (r.items || []).length ? r.items.map(x => `<div class="item"><h4>${socialEsc(x.ten)}</h4><p>${socialEsc(x.do_tinh_khiet_ten||'')} ${Number(x.do_tinh_khiet||0)}% · x${dungeonFmt(x.qty)}</p><details class="pill-effect-detail"><summary>💊 Xem tác dụng</summary><p class="muted">${socialEsc(x.mo_ta||'Chưa có mô tả hiệu ứng.').replace(/\r?\n/g,'<br>')}</p></details><footer><button class="blue small" onclick="dungeonItem('${String(x.vp_key).replace(/'/g, "\\'")}')">Sử dụng</button></footer></div>`).join('') : '<p class="muted">Không có vật phẩm có thể dùng trong Bí Cảnh.</p>'; $('dungeonPicker')?.classList.remove('hidden') } catch (e) { toast(e.message, true) }
}
async function dungeonItem(key) { closeDungeonPicker(); return dungeonApplyAction(api('/api/dungeon/item', { method: 'POST', body: JSON.stringify({ item_id: key }) }), false) }
chooseDungeonBuff = async function (key) {
    try { const r = await api('/api/dungeon/choose-buff', { method: 'POST', body: JSON.stringify({ buff_key: key }) }); toast(r.message); renderDungeonCombat(r.dungeon) } catch (e) { toast(e.message, true) }
};
leaveDungeon = async function () {
    if (!(await ttConfirm({title:'Rời Bí Cảnh', message:'Rời Bí Cảnh sẽ kết thúc lượt hiện tại và mất tiến độ của lượt này.', confirmText:'Rời Bí Cảnh', cancelText:'Ở lại', danger:true}))) return;
    try { const r = await api('/api/dungeon/leave', { method: 'POST' }); toast(r.message); __dungeonLocked = false; document.body.classList.remove('dungeon-modal-open'); $('dungeonBattleModal')?.classList.add('hidden'); await refresh(); await loadDungeon() } catch (e) { toast(e.message, true) }
};
const __v23OpenPage = openPage;
openPage = function (name) { if (__dungeonLocked && name !== 'dungeon') { toast('Đang ở trong Bí Cảnh. Chỉ có thể chiến đấu hoặc Rời Bí Cảnh.', true); return } __v23OpenPage(name); if (name === 'dungeon') loadDungeon() };
const __v23ShowGame = showGame;
showGame = function () { __v23ShowGame(); setTimeout(() => loadDungeon(), 120) };
document.addEventListener('keydown', e => { if (__dungeonLocked && e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); toast('Không thể đóng Bí Cảnh bằng ESC.', true) } }, true);
$('dungeonBattleModal')?.addEventListener('click', e => { if (e.target.classList.contains('battle-backdrop')) { e.preventDefault(); toast('Bí Cảnh đang khóa. Hãy hoàn thành, thất bại hoặc bấm Rời Bí Cảnh.', true) } });

function toggleDungeonStats() {
    const stats = document.getElementById('dungeonBattleStats');
    const btn = document.getElementById('toggleDungeonStatsBtn');

    if (!stats || !btn) return;

    const hidden = stats.classList.toggle(
        'dungeon-stats-mobile-hidden'
    );

    btn.textContent = hidden
        ? 'Hiện chỉ số'
        : 'Ẩn chỉ số';
}
// ===== V41: Linh Thú =====
function petFmt(n) { return Number(n || 0).toLocaleString('vi-VN') }
function petTime(sec) { sec = Math.max(0, Number(sec || 0)); const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = Math.floor(sec % 60); return h ? `${h}g ${m}p` : (m ? `${m}p ${s}s` : `${s}s`) }
function petSkillList(skills) {
    const a = (skills || []).filter(x => Number(x.loai) === 0), p = (skills || []).filter(x => Number(x.loai) === 1);
    return `<details class="pet-skills"><summary>Kỹ năng · ${a.length} chủ động / ${p.length} bị động</summary><div>${a.map(x => `<p><b>${ICON_SWORD} ${socialEsc(x.ten)}</b><br><small>${socialEsc(x.mo_ta || '')}</small></p>`).join('')}${p.map(x => `<p><b>☯️ ${socialEsc(x.ten)}</b><br><small>${socialEsc(x.mo_ta || '')}</small></p>`).join('')}</div></details>`;
}
async function loadPets() {
    if (!token) return; const eggs = $('petEggs'), list = $('petList'); if (!eggs || !list) return;
    try {
        const r = await api('/api/linh-thu?_=' + Date.now()), pets = r.pets || [], es = r.eggs || [], foods = r.foods || [];
        if ((r.departed || []).length) toast('Linh Thú đã rời đi vì hết độ no: ' + r.departed.join(', '), true);
        const actives = pets.filter(x => x.dang_chien_dau), slots = Number(r.chien_dau_slots || 1);
        $('petActive').innerHTML = actives.length ? `${ICON_SWORD} Đồng hành (${actives.length}/${slots}): ` + actives.map(a => `<b>${socialEsc(a.ten)}</b> · ${socialEsc(a.pham_cap)} · ${socialEsc(a.he_ten)}`).join(' &nbsp;|&nbsp; ') : `Chưa có Linh Thú đồng hành chiến đấu${slots > 1 ? ` (được mang tối đa ${slots} con nhờ Song Thú)` : ''}.`;
        $('petCapacity').textContent = `Kho trứng ${es.length}/${Number(r.egg_limit || 10)} · Linh Thú ${pets.length}/${Number(r.pet_limit || 10)}`;
        eggs.innerHTML = es.length ? es.map(e => `<div class="pet-card egg-card"><div class="pet-icon">🥚</div><h4>${socialEsc(e.ten)}</h4><p>${socialEsc(e.pham_cap)}</p><div class="pet-progress"><i style="width:${e.status ? Math.max(0, Math.min(100, (1 - Number(e.remaining || 0) / Math.max(1, Number(e.duration || 1))) * 100)) : 0}%"></i></div><footer>${Number(e.status) === 0 ? `<button class="gold small" onclick="hatchPetEgg(${Number(e.id)})">Ấp trứng</button>` : (e.ready ? `<button class="purple small" onclick="claimPetEgg(${Number(e.id)})">Nhận Linh Thú</button>` : `<span>⏳ ${petTime(e.remaining)}</span>`)}</footer></div>`).join('') : '<p class="muted">Kho trứng đang trống.</p>';
        list.innerHTML = pets.length ? pets.map(p => {
            const expPct = Math.max(0, Math.min(100, Number(p.exp || 0) / Math.max(1, Number(p.exp_need || 1)) * 100));
            const hungerPct = Math.max(0, Math.min(100, Number(p.do_no || 0)));
            const fav = (p.favorite_foods || []).map(x => socialEsc(x.ten)).join(', ') || 'Chưa cấu hình';
            const foodOpts = foods.map(f => `<option value="${Number(f.id)}">${socialEsc(f.ten)} ×${Number(f.qty)}</option>`).join('');
            return `<div class="pet-card ${p.dang_chien_dau ? 'pet-active' : ''}"><div class="pet-head"><div class="pet-icon">${ICON_PET}</div><div><h4>${socialEsc(p.ten)}</h4><p>${socialEsc(p.pham_cap)} · Hệ ${socialEsc(p.he_ten)} · ${Number(p.ratio)}% chỉ số cùng cảnh giới</p></div></div><div class="pet-stats"><span>❤️ ${petFmt(p.stats?.hp)}</span><span>${ICON_SWORD} ${petFmt(p.stats?.atk)}</span><span>🛡️ ${petFmt(p.stats?.def)}</span><span>💠 ${petFmt(p.stats?.noi_nang)}</span></div><p><b>${socialEsc(p.realm)}${Number(p.stage) > 0 ? ' Tầng ' + Number(p.stage) : ''}</b> · EXP ${petFmt(p.exp)}/${petFmt(p.exp_need)}</p><div class="pet-progress"><i style="width:${expPct}%"></i></div><p>🍖 Độ no <b>${Number(p.do_no)}/100</b>${p.dang_san_vat ? ' · 🌿 Đang thu thập Sản vật' : ''}</p><div class="pet-progress hunger"><i style="width:${hungerPct}%"></i></div><p class="muted">Ưa thích: ${fav}</p>${petSkillList(p.skills)}<div class="pet-actions">${p.dang_chien_dau ? `<button class="ghost small" onclick="unequipPet()">Cho nghỉ chiến</button>` : `<button class="red small" ${p.dang_san_vat ? 'disabled' : ''} onclick="equipPet(${Number(p.id)})">Đồng hành</button>`}<select id="petFood-${Number(p.id)}" ${foods.length ? '' : 'disabled'}><option value="">Chọn thức ăn</option>${foodOpts}</select><button class="blue small" ${foods.length ? '' : 'disabled'} onclick="feedPet(${Number(p.id)})">Cho ăn</button></div></div>`;
        }).join('') : '<p class="muted">Chưa có Linh Thú đã nở.</p>';
    } catch (e) { list.innerHTML = `<p class="muted">${socialEsc(e.message)}</p>` }
}
async function hatchPetEgg(id) { try { const r = await api('/api/linh-thu/ap', { method: 'POST', body: JSON.stringify({ egg_id: Number(id) }) }); toast(r.message); await loadPets() } catch (e) { toast(e.message, true) } }
async function claimPetEgg(id) { try { const r = await api('/api/linh-thu/nhan', { method: 'POST', body: JSON.stringify({ egg_id: Number(id) }) }); toast(r.message); await loadPets() } catch (e) { toast(e.message, true) } }
async function equipPet(id) { try { const r = await api('/api/linh-thu/trang-bi', { method: 'POST', body: JSON.stringify({ pet_id: Number(id) }) }); toast(r.message); await loadPets(); await loadResources() } catch (e) { toast(e.message, true) } }
async function unequipPet() { try { const r = await api('/api/linh-thu/thao', { method: 'POST' }); toast(r.message); await loadPets(); await loadResources() } catch (e) { toast(e.message, true) } }
async function feedPet(id) { const sel = $('petFood-' + id), item_id = Number(sel?.value || 0); if (!item_id) return toast('Hãy chọn thảo dược hoặc khoáng vật làm thức ăn.', true); try { const r = await api('/api/linh-thu/cho-an', { method: 'POST', body: JSON.stringify({ pet_id: Number(id), item_id }) }); toast(r.message); await loadPets(); await loadInventory() } catch (e) { toast(e.message, true) } }
const __v41OpenPage = openPage;
openPage = function (name) { __v41OpenPage(name); if (name === 'pets') loadPets(); if (name === 'resources') loadResources() };


// ===== Hệ thống Nhiệm Vụ Nhập Môn =====
async function loadQuestGuide() {
    if (!token) return;
    const box = document.getElementById('questGuide');
    if (!box) return;
    try {
        const r = await api('/api/quests?_=' + Date.now());
        const q = r.current;
        if (!q) {
            box.innerHTML = `<div class="mode-info"><b>✅ Lộ trình nhập môn đã hoàn tất</b><br><small>Đạo hữu đã có thể tự do hành tẩu.</small></div>`;
            return;
        }
        const pct = Math.max(0, Math.min(100, Number(q.tien_do || 0) / Math.max(1, Number(q.muc_tieu || 1)) * 100));
        const reward = q.thuong || {};
        const rewardText = welfareRewardText(reward);
        box.innerHTML = `<article class="glass panel quest-guide-card">
            <div class="section-title"><span>Chương ${Number(q.chuong)} · ${socialEsc(q.ten)}</span><b>${Number(r.completed)}/${Number(r.total)}</b></div>
            <p>${socialEsc(q.mo_ta || '')}</p>
            <div class="profession-progress"><i style="width:${pct}%"></i></div>
            <p class="muted">Tiến độ: <b>${Number(q.tien_do || 0)}/${Number(q.muc_tieu || 1)}</b>${rewardText ? ` · Thưởng: ${socialEsc(rewardText)}` : ''}</p>
            ${Number(q.trang_thai) === 2 ? `<button class="gold" onclick="claimQuestReward(${Number(q.id)})">Nhận thưởng</button>` : '<button class="ghost" disabled>Đang thực hiện</button>'}
        </article>`;
    } catch (e) {
        box.innerHTML = `<p class="muted">${socialEsc(e.message || 'Không tải được nhiệm vụ.')}</p>`;
    }
}

async function claimQuestReward(id) {
    try {
        const r = await api('/api/quests/' + Number(id) + '/claim', { method: 'POST' });
        toast((r.message || 'Đã nhận thưởng') + (r.reward?.length ? ': ' + r.reward.join(', ') : ''));
        await refresh();
        await loadQuestGuide();
    } catch (e) {
        toast(e.message, true);
    }
}


async function markQuestUiEvent(event, data={}) {
    try { await api('/api/quests/ui-event',{method:'POST',body:JSON.stringify({event,data})}); await loadQuestGuide(); } catch(e) {}
}



// ===== V45: VIP + Nhiệm vụ hằng ngày + Giftcode + Điểm danh =====
function welfareItemName(item) {
    item = item || {};

    if (item.ten) return String(item.ten);
    if (item.name) return String(item.name);

    const rawId = item.item ?? item.id_vp ?? item.vp_key ?? '?';
    const id = Number(rawId);

    // Tiền tệ chính của game.
    if (id === 900001) return 'Linh Thạch';

    return 'Vật phẩm ' + rawId;
}

function welfareRewardText(reward) {
    reward = reward || {};

    const a = [];

    if (reward.linh_thach) {
        a.push(
            Number(reward.linh_thach).toLocaleString('vi-VN') +
            ' Linh Thạch'
        );
    }

    if (reward.exp) {
        a.push(
            Number(reward.exp).toLocaleString('vi-VN') +
            ' EXP'
        );
    }

    if (reward.co_duyen) {
        a.push(
            Number(reward.co_duyen).toLocaleString('vi-VN') +
            ' Cơ Duyên'
        );
    }

    (reward.items || []).forEach(x => {
        const ten = welfareItemName(x);

        const soLuong = Number(
            x.sl ??
            x.so_luong ??
            1
        );

        a.push(
            `${ten} x${soLuong.toLocaleString('vi-VN')}`
        );
    });

    return a.join(' · ') || 'Chưa cấu hình quà';
}


async function loadWelfare() {
    if (!token) return;

    const qg = $('dailyQuestGrid');
    const cg = $('checkinGrid');

    try {

        const r = await api(
            '/api/welfare?_=' + Date.now()
        );

        const vip = !!r.isvip;

        if ($('vipWelfareInfo')) {

            $('vipWelfareInfo').innerHTML = vip
                ? `
                    <b>✨ VIP · Khí Vận Chi Tử</b><br>
                    +1 lượt Bí Cảnh/ngày ·
                    Điểm danh x2 ·
                    +30% EXP Tu luyện/Bế Quan ·
		    Có thể cùng thu thập sản vật với linh thú ·
		    Có nút tự động đánh tại lịch luyện ·
                  `
                : `
                    <b>Tu sĩ thường</b><br>
                    VIP nhận thêm 1 lượt Bí Cảnh/ngày,
                    x2 điểm danh và
                    +30% EXP Tu luyện/Bế Quan, thêm
		    2 lượt tìm kiếm sản vật cùng 1 thời điểm, 
		    Nút tự động đánh tại lịch luyện.
                  `;
        }


        // =====================================================
        // NHIỆM VỤ HẰNG NGÀY
        // =====================================================

        const rows = r.daily?.rows || [];

        if (qg) {

            qg.innerHTML = rows.length
                ? rows.map(x => {

                    const tienDo =
                        Number(x.tien_do || 0);

                    const mucTieu =
                        Math.max(
                            1,
                            Number(x.muc_tieu || 1)
                        );

                    const pct =
                        Math.max(
                            0,
                            Math.min(
                                100,
                                tienDo / mucTieu * 100
                            )
                        );

                    const done =
                        Number(x.trang_thai) >= 2;

                    const claimed =
                        Number(x.trang_thai) >= 3;

                    return `
                        <div class="item">

                            <h4>
                                ${socialEsc(x.ten)}
                            </h4>

                            <p>
                                Tiến độ
                                <b>
                                    ${tienDo.toLocaleString('vi-VN')}
                                    /
                                    ${mucTieu.toLocaleString('vi-VN')}
                                </b>
                            </p>

                            <div class="profession-progress">
                                <i style="width:${pct}%"></i>
                            </div>

                            <p class="muted">
                                Thưởng:
                                ${socialEsc(
                                    welfareRewardText(
                                        x.thuong
                                    )
                                )}
                            </p>

                            <footer>

                                <span>
                                    ${
                                        claimed
                                            ? '✅ Đã nhận'
                                            : done
                                                ? '🎁 Hoàn thành'
                                                : 'Đang thực hiện'
                                    }
                                </span>

                                ${
                                    done && !claimed
                                        ? `
                                            <button
                                                class="gold small"
                                                onclick="claimDailyQuest(${Number(x.config_id)})"
                                            >
                                                Nhận thưởng
                                            </button>
                                          `
                                        : ''
                                }

                            </footer>

                        </div>
                    `;

                }).join('')

                : `
                    <p class="muted">
                        Chưa cấu hình nhiệm vụ hằng ngày.
                    </p>
                  `;
        }


        // =====================================================
        // ĐIỂM DANH
        // =====================================================

        const ci =
            r.checkin || {};

        const day =
            Number(
                ci.day || 1
            );


        if ($('checkinSummary')) {

            $('checkinSummary').innerHTML =
                `
                Hôm nay nhận mốc
                <b>Ngày ${day}/30</b>

                ${
                    vip
                        ? ' · <b>VIP x2 quà</b>'
                        : ''
                }.

                Sau ngày 30 sẽ quay lại ngày 1.
                `;
        }


        if ($('checkinBtn')) {

            $('checkinBtn').disabled =
                !ci.can_claim;

            $('checkinBtn').textContent =
                ci.can_claim
                    ? 'Điểm danh hôm nay'
                    : 'Hôm nay đã điểm danh';
        }


        if (cg) {

            cg.className =
                'checkin-grid';


            cg.innerHTML =
                (ci.rewards || [])
                    .map(x => {

                        const active =
                            Number(x.ngay_thu)
                            === day;


                        const rewardText = welfareRewardText(
                            x.thuong || { items: x.items || [] }
                        );
                        const itemText = socialEsc(rewardText)
                            .replaceAll(' · ', '<br>');


                        return `
                            <div
                                class="
                                    checkin-day
                                    ${active ? 'current' : ''}
                                "
                            >

                                <div class="checkin-day-number">
                                    Ngày ${Number(x.ngay_thu)}
                                </div>

                                <div class="checkin-reward">
                                    ${itemText}
                                </div>

                                ${
                                    active
                                        ? `
                                            <div class="checkin-current">
                                                ← Mốc hiện tại
                                            </div>
                                          `
                                        : ''
                                }

                            </div>
                        `;

                    })
                    .join('');
        }


    } catch (e) {

        if (qg) {

            qg.innerHTML =
                `
                <p class="muted">
                    ${socialEsc(
                        e.message ||
                        'Không tải được Phúc Lợi.'
                    )}
                </p>
                `;
        }

        if (cg) {

            cg.innerHTML =
                `
                <p class="muted">
                    Không tải được dữ liệu điểm danh.
                </p>
                `;
        }
    }
}


async function claimDailyQuest(id) {

    try {

        const r = await api(
            '/api/daily-quests/' +
            Number(id) +
            '/claim',
            {
                method: 'POST'
            }
        );


        if (r.player) {

            player = r.player;

            renderPlayer();
        }


        toast(
            (r.message || 'Đã nhận thưởng') +
            (
                r.reward?.length
                    ? ': ' + r.reward.join(', ')
                    : ''
            )
        );


        await loadWelfare();


    } catch (e) {

        toast(
            e.message,
            true
        );
    }
}


async function claimDailyCheckin() {

    try {

        const r = await api(
            '/api/checkin/claim',
            {
                method: 'POST'
            }
        );


        if (r.player) {

            player = r.player;

            renderPlayer();
        }


        toast(
            (r.message || 'Điểm danh thành công') +
            (
                r.reward?.length
                    ? ': ' + r.reward.join(', ')
                    : ''
            )
        );


        await loadWelfare();


    } catch (e) {

        toast(
            e.message,
            true
        );
    }
}


async function redeemGiftcode() {

    const code =
        String(
            $('giftcodeInput')?.value || ''
        ).trim();


    if (!code) {

        return toast(
            'Hãy nhập Giftcode.',
            true
        );
    }


    try {

        const r = await api(
            '/api/giftcode/redeem',
            {
                method: 'POST',

                body: JSON.stringify({
                    code: code
                })
            }
        );


        if (r.player) {

            player = r.player;

            renderPlayer();
        }


        toast(
            (r.message || 'Nhận Gift thành công') +
            (
                r.reward?.length
                    ? ': ' + r.reward.join(', ')
                    : ''
            )
        );


        if ($('giftcodeInput')) {

            $('giftcodeInput').value = '';
        }


        await loadInventory();

        await loadWelfare();


    } catch (e) {

        toast(
            e.message,
            true
        );
    }
}

let __cultivateLocalReadyAt = 0;
let __cultivateLastServerCooldown = null;

function syncCultivateLocalDeadline(force = false) {
    if (!player) return 0;

    const c = player.cultivation || {};
    const now = Date.now() / 1000;
    const absoluteReadyAt = Number(player.cultivate_ready_at || 0);
    const serverCooldown = Math.max(
        0,
        Number(c.cooldown ?? player.cultivate_cd ?? 0)
    );

    // Nếu backend có timestamp tuyệt đối thì đây là nguồn chuẩn nhất.
    if (absoluteReadyAt > now) {
        __cultivateLocalReadyAt = absoluteReadyAt;
    } else if (serverCooldown > 0) {
        const localLeft = Math.max(
            0,
            Math.ceil(__cultivateLocalReadyAt - now)
        );

        // Khởi tạo khi chưa có timer local, hoặc khi vừa Tu luyện tạo ra
        // một cooldown mới lớn hơn rõ rệt so với timer đang chạy.
        const isNewCooldown =
            force ||
            __cultivateLocalReadyAt <= 0 ||
            (__cultivateLastServerCooldown !== null &&
             serverCooldown > __cultivateLastServerCooldown + 1) ||
            serverCooldown > localLeft + 2;

        if (isNewCooldown) {
            __cultivateLocalReadyAt = now + serverCooldown;
        }
    }

    __cultivateLastServerCooldown = serverCooldown;
    return __cultivateLocalReadyAt;
}

function renderCultivateCountdown() {
    if (!player) return;

    const c = player.cultivation || {};
    const homeCd = Number(c.dong_phu_cooldown_reduction_percent || 0);
    const retreating = !!c.retreat?.active;
    const now = Date.now() / 1000;

    syncCultivateLocalDeadline(false);

    let left = 0;
    if (__cultivateLocalReadyAt > now) {
        left = Math.max(
            0,
            Math.ceil(__cultivateLocalReadyAt - now)
        );
    }

    player.cultivate_cd = left;
    if (player.cultivation) {
        player.cultivation.cooldown = left;
    }

    let text = '';
    if (retreating) {
        const retreatLeft = Math.max(
            0,
            Number(c.retreat?.remaining || 0)
        );
        text = `🌙 Đang Bế Quan · còn ${retreatLeft}s`;
    } else if (left > 0) {
        text = `⏳ ${left}s${homeCd > 0 ? ` · Tụ Linh Trận -${homeCd}%` : ''}`;
    } else {
        text = `✅ Sẵn sàng${homeCd > 0 ? ` · Tụ Linh Trận -${homeCd}%` : ''}`;
    }

    // Giữ bộ đếm nằm NGOÀI nút và ở bên phải.
    document.querySelectorAll('[data-cultivate-countdown]').forEach(el => {
        el.textContent = text;
    });

    // Ẩn vị trí cooldown cũ để không hiển thị trùng.
    const oldEl = $('cultivateCd');
    if (oldEl) {
        oldEl.textContent = '';
        oldEl.classList.add('hidden');
    }

    // Khóa / mở nút trực tiếp theo timer local.
    document.querySelectorAll('.cultivate-action-btn').forEach(btn => {
        btn.disabled = retreating || left > 0;
        btn.classList.toggle('disabled', btn.disabled);
    });

    if (left <= 0 && __cultivateLocalReadyAt > 0) {
        __cultivateLocalReadyAt = 0;
        player.cultivate_ready_at = 0;
        player.cultivate_cd = 0;
        if (player.cultivation) {
            player.cultivation.cooldown = 0;
        }
    }
}

// ===== V46: đếm ngược VIP =====
function formatVipRemaining(seconds) {
    seconds=Math.max(0,Math.floor(Number(seconds||0)));
    const d=Math.floor(seconds/86400); seconds%=86400;
    const h=Math.floor(seconds/3600); seconds%=3600;
    const m=Math.floor(seconds/60); const s=seconds%60;
    return `${d} ngày ${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`;
}
function renderVipCountdown() {
    const el=$('vipStatusLine'); if (!el || !player) return;
    if (!player.isvip) { el.classList.add('hidden'); el.textContent=''; return; }
    el.classList.remove('hidden');
    const until=Number(player.vip_until||0);
    if (until<=0) { el.innerHTML='<b>✨ VIP đang hoạt động</b>'; return; }
    const left=Math.max(0,Math.floor(until-Date.now()/1000));
    el.innerHTML=`<b>✨ VIP còn:</b> ${formatVipRemaining(left)}`;
    if (left<=0) refresh().catch(()=>{});
}
setInterval(()=>{ if (player?.isvip) renderVipCountdown(); },1000);



// ===== V69 · Hành Trình Khởi Đạo 20 phút đầu =====
let __khoiDaoData = null;
let __khoiDaoCollapsed = false;

function formatKhoiDaoTime(sec){
    sec=Math.max(0,Math.floor(Number(sec||0)));
    const m=Math.floor(sec/60), s=sec%60;
    return `${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`;
}
function toggleKhoiDaoPanel(){
    __khoiDaoCollapsed=!__khoiDaoCollapsed;
    const panel=$('khoiDaoPanel'), btn=$('khoiDaoToggleBtn');
    if(panel) panel.classList.toggle('hidden',__khoiDaoCollapsed);
    if(btn) btn.textContent=__khoiDaoCollapsed?'Mở các mốc':'Thu gọn';
}
function goKhoiDao(id){
    id=Number(id||0);
    if(id===1 || id===2){ openPage('home'); return; }
    if(id===3 || id===6){ openPage('fight'); return; }
    if(id===4){
        openPage('cultivate');
        setTimeout(()=>{ try{ openSkillLoadout(); }catch(e){} },180);
        return;
    }
    if(id===5){ openPage('city'); return; }
    openPage('cultivate');
}
function renderFirstJourney(){
    const data=__khoiDaoData, sum=$('khoiDaoSummary'), panel=$('khoiDaoPanel');
    if(!sum||!panel) return;
    if(!data){ sum.textContent='Đang dò Đạo Duyên Khởi Hành...'; panel.innerHTML=''; return; }
    // V108: nhận xong toàn bộ quà Khởi Đạo thì Tu Tiên Chỉ Dẫn tự ẩn khỏi Động Phủ.
    const guidePanel=document.querySelector('#page-cultivate .dong-phu-guide-panel');
    if(guidePanel) guidePanel.classList.toggle('hidden', !!data.completed);
    if(data.completed){ panel.innerHTML=''; return; }
    const claimed=Number(data.claimed_count||0), total=Number(data.total||6);
    const pct=Math.max(0,Math.min(100,Math.round((claimed/Math.max(1,total))*100)));
    const next=(data.milestones||[]).find(x=>!x.claimed);
    sum.innerHTML=`<div class="khoi-dao-summary-row"><span>Ấn Khởi Đạo <b>${claimed}/${total}</b></span><span>${data.completed?'✅ Đã hoàn thành':next?`Mốc kế: ${esc(next.title)} · ${next.time_ok?'đã mở':`còn ${formatKhoiDaoTime(next.time_remaining)}`}`:'Hoàn tất'}</span></div><div class="khoi-dao-progress"><i style="width:${pct}%"></i></div>`;
    panel.classList.toggle('hidden',__khoiDaoCollapsed);
    panel.innerHTML=(data.milestones||[]).map((m,i)=>{
        const state=m.claimed?'claimed':m.can_claim?'ready':m.objective_done&&m.time_ok?'waiting':'locked';
        const timeText=m.time_ok?'⏱️ Đã mở mốc':`⏱️ Mở sau ${formatKhoiDaoTime(m.time_remaining)}`;
        const objective=`${Math.min(Number(m.progress||0),Number(m.target||1))}/${Number(m.target||1)}`;
        const button=m.claimed
            ? '<button class="ghost small" disabled>Đã nhận</button>'
            : m.can_claim
                ? `<button class="gold small" onclick="claimKhoiDao(${Number(m.id)})">Nhận thưởng</button>`
                : `<div class="khoi-dao-action-stack"><button class="blue small" onclick="goKhoiDao(${Number(m.id)})">Đi tới</button><button class="ghost small" disabled>Chưa đủ</button></div>`;
        return `<article class="khoi-dao-step ${state}">
            <div class="khoi-dao-index">${m.claimed?'✓':i+1}</div>
            <div class="khoi-dao-main"><div class="khoi-dao-title"><b>${esc(m.title)}</b><span>Mốc ${Number(m.minute)} phút</span></div>
            <p>${esc(m.desc)}</p><div class="khoi-dao-meta"><span>${timeText}</span><span>🎯 ${objective}</span></div>
            <small>🎁 ${esc(m.reward_text||'')}</small></div>
            <div class="khoi-dao-action">${button}</div>
        </article>`;
    }).join('');
}
async function loadFirstJourney(){
    const sum=$('khoiDaoSummary');
    if(!sum) return;
    try{
        __khoiDaoData=await api('/api/khoi-dao');
        renderFirstJourney();
    }catch(e){
        sum.textContent='Không tải được Hành Trình Khởi Đạo: '+e.message;
    }
}
async function claimKhoiDao(id){
    try{
        const r=await api(`/api/khoi-dao/${Number(id)}/claim`,{method:'POST'});
        __khoiDaoData=r.payload||__khoiDaoData;
        renderFirstJourney();
        await refresh();
        toast((r.message||'Đã nhận thưởng')+(r.reward?.length?': '+r.reward.join(', '):''));
    }catch(e){ toast(e.message,true); }
}
setInterval(()=>{
    if(!__khoiDaoData || __khoiDaoData.completed) return;
    __khoiDaoData.elapsed_seconds=Number(__khoiDaoData.elapsed_seconds||0)+1;
    for(const m of (__khoiDaoData.milestones||[])){
        if(m.time_ok) continue;
        m.time_remaining=Math.max(0,Number(m.time_remaining||0)-1);
        if(m.time_remaining<=0){ m.time_ok=true; }
    }
    if($('page-cultivate')?.classList.contains('active')) renderFirstJourney();
},1000);
window.toggleKhoiDaoPanel=toggleKhoiDaoPanel;
window.claimKhoiDao=claimKhoiDao;

// ===== V57: Bài trí Động Phủ =====
const __dongPhuSlotNames = {tu_linh_tran:'Tụ Linh Trận',da_linh_chau:'Dạ Linh Châu',giuong:'Giường / Linh Sàng',noi_that:'Nội thất'};
function dongPhuDuration(sec) {
    sec=Math.max(0,Number(sec||0));
    const d=Math.floor(sec/86400), h=Math.floor((sec%86400)/3600), m=Math.floor((sec%3600)/60);
    if (d>0) return `${d} ngày ${h} giờ`;
    if (h>0) return `${h} giờ ${m} phút`;
    return `${Math.max(1,m)} phút`;
}
function dongPhuOptText(opts=[]) {
    const names={30:'Giảm chờ Tu luyện',31:'EXP Bế Quan',32:'Lượng hồi ngoài chiến đấu',33:'Tốc độ hồi ngoài chiến đấu',34:'HP hồi thêm khi thất bại',35:'Khí vận'};
    const percent=new Set([30,31,32,33,34]);
    return (opts||[]).map(x=>{ const id=Number(x.id??x.id_chi_so??0),v=Math.floor(Number(x.value??x.gia_tri??0)); return names[id]?`${names[id]} ${id===30?'-':'+'}${v}${percent.has(id)?'%':''}`:''; }).filter(Boolean).join(' · ');
}
function closeDongPhuDecor(){ $('dongPhuDecorModal')?.classList.add('hidden'); }
async function openDongPhuDecor(){ $('dongPhuDecorModal')?.classList.remove('hidden'); await loadDongPhuDecor(); }
async function loadDongPhuDecor(){
    const activeBox=$('dongPhuActiveGrid'), itemBox=$('dongPhuCandidateGrid'), sum=$('dongPhuBonusSummary');
    if (!activeBox || !itemBox || !sum) return;
    try {
        const r=await api('/api/dong-phu/bai-tri?_='+Date.now()), active=r.active||[], candidates=r.candidates||[], b=r.bonuses||{};
        const byType=new Map(active.map(x=>[String(x.loai),x]));
        const parts=[];
        if (Number(b.cultivation_cd_reduction_percent)>0) parts.push(`Tu luyện chờ -${Number(b.cultivation_cd_reduction_percent).toLocaleString('vi-VN')}%`);
        if (Number(b.retreat_exp_bonus_percent)>0) parts.push(`EXP Bế Quan +${Number(b.retreat_exp_bonus_percent).toLocaleString('vi-VN')}%`);
        if (Number(b.regen_amount_bonus_percent)>0) parts.push(`Lượng hồi +${Number(b.regen_amount_bonus_percent).toLocaleString('vi-VN')}%`);
        if (Number(b.regen_speed_bonus_percent)>0) parts.push(`Tốc độ hồi +${Number(b.regen_speed_bonus_percent).toLocaleString('vi-VN')}%`);
        if (Number(b.respawn_hp_bonus_percent)>0) parts.push(`Hồi khi thất bại +${Number(b.respawn_hp_bonus_percent).toLocaleString('vi-VN')}% HP tối đa`);
        if (Number(b.luck_flat)>0) parts.push(`Khí vận +${Number(b.luck_flat).toLocaleString('vi-VN')}`);
        sum.textContent=parts.length?'Hiệu lực hiện tại: '+parts.join(' · '):'Động Phủ chưa có bài trí tăng cường.';
        activeBox.innerHTML=Object.entries(__dongPhuSlotNames).map(([key,name])=>{
            const x=byType.get(key);
            if (!x) return `<div class="item"><div class="icon">🏡</div><h4>${name}</h4><p class="muted">Chưa bài trí</p></div>`;
            const opt=dongPhuOptText(x.opts||[]);
            return `<div class="item"><div class="icon">🏡</div><h4>${alchemyEsc(x.ten)}</h4><span style="color:${x.ma_mau||'#f4f4f4'}">${alchemyEsc(x.do_tinh_khiet_ten||'')} · ${alchemyEsc(name)}</span>${opt?`<p class="option-line">${alchemyEsc(opt)}</p>`:''}<footer><span>Còn ${dongPhuDuration(x.remaining_seconds)}</span></footer></div>`;
        }).join('');
        itemBox.innerHTML=candidates.length?candidates.map(x=>{
            const occupied=byType.has(String(x.loai)),opt=dongPhuOptText(x.opts||[]);
            return `<div class="item"><div class="icon">🏡</div><h4>${alchemyEsc(x.ten)}</h4><span style="color:${x.do_tinh_khiet_mau||'#f4f4f4'}">${alchemyEsc(x.do_tinh_khiet_ten||'')} · ${alchemyEsc(x.loai_ten||'')}</span>${opt?`<p class="option-line">${alchemyEsc(opt)}</p>`:''}<p class="muted">Hiệu lực sau bài trí: ${dongPhuDuration(x.duration_seconds)}</p><footer><span>x${Number(x.qty||1)}</span><button class="gold small" ${occupied?'disabled':''} onclick="placeDongPhu('${String(x.vp_key).replace(/'/g,"\'")}')">${occupied?'Vị trí đang dùng':'Bài trí'}</button></footer></div>`;
        }).join(''):'<p class="muted">Giới Chỉ chưa có vật phẩm bài trí. Hãy tới Động Phủ Các trong thành để mua.</p>';
    } catch(e) { sum.textContent=e.message; activeBox.innerHTML=''; itemBox.innerHTML=''; }
}
async function placeDongPhu(vpKey){
    try { const r=await api('/api/dong-phu/bai-tri',{method:'POST',body:JSON.stringify({vp_key:vpKey})}); if(r.player){player=r.player;renderPlayer();} toast(r.message); await loadDongPhuDecor(); }
    catch(e){toast(e.message,true)}
}

// ===== V47: Chat riêng nhiều Đạo Hữu + Giao dịch trực tiếp =====
let __privateChatTarget = 0;
let __privateChatLastId = 0;
let __privateChatLoading = false;
let __privateChatContacts = [];
let __privateNotifySeen = new Map();
let __privateNotifyInitialized = false;
let __privateNotifyBusy = false;
let __privateNotifyToken = '';
let __tradeSessionId = 0;
let __tradeInventory = [];
let __tradeRoomBusy = false;

function privateChatTime(ts) {
    return new Date(Number(ts || 0) * 1000).toLocaleTimeString('vi-VN', {hour:'2-digit', minute:'2-digit'});
}
function privateChatRow(x) {
    const mine = Number(x.nguoi_gui) === Number(player?.user_id);
    return `<div class="private-message ${mine ? 'mine' : 'theirs'}"><div>${socialEsc(x.noi_dung)}</div><small>${privateChatTime(x.created_at)}</small></div>`;
}
async function loadPrivateChatContacts() {
    if (!token) return;
    const box=$('privateChatContacts'); if (!box) return;
    try {
        const r=await api('/api/chat/private/contacts?_='+Date.now());
        __privateChatContacts=r.rows||[];
        box.innerHTML=__privateChatContacts.length?__privateChatContacts.map(x=>`<button class="private-contact ${Number(x.user_id)===Number(__privateChatTarget)?'active':''}" onclick="selectPrivateChat(${Number(x.user_id)},'${socialEsc(x.ten).replace(/'/g,'&#39;')}')"><span>${Number(x.gioi_tinh)===1?'🌸':'⚔️'}</span><span><b>${socialEsc(x.ten)}</b><small>${x.online?'● Online':'● Offline'}${x.last_message?' · '+socialEsc(x.last_message).slice(0,45):''}</small></span>${Number(x.unread)>0?`<i>${Number(x.unread)}</i>`:''}</button>`).join(''):'<p class="muted">Bạn chưa có Đạo Hữu/Đạo Lữ để chat riêng.</p>';
    } catch(e) { box.innerHTML=`<p class="muted">${socialEsc(e.message)}</p>`; }
}
async function openPrivateChat(targetId=0,targetName='') {
    $('privateChatDock')?.classList.remove('hidden');
    await loadPrivateChatContacts();
    if (Number(targetId)>0) selectPrivateChat(Number(targetId),targetName||(__privateChatContacts.find(x=>Number(x.user_id)===Number(targetId))?.ten||''));
}
function closePrivateChat() { $('privateChatDock')?.classList.add('hidden'); }
async function selectPrivateChat(id,name='') {
    __privateChatTarget=Number(id); __privateChatLastId=0;
    const found=__privateChatContacts.find(x=>Number(x.user_id)===__privateChatTarget);
    if ($('privateChatTitle')) $('privateChatTitle').innerHTML=`Đang chat với <b>${socialEsc(name||found?.ten||'Đạo Hữu')}</b>${found?.online?' · <span class="online-dot">● Online</span>':''}`;
    await loadPrivateChatContacts(); await loadPrivateMessages(true);
    $('privateChatInput')?.focus();
}
async function loadPrivateMessages(reset=false) {
    if (!token || !__privateChatTarget || __privateChatLoading) return;
    __privateChatLoading=true;
    try {
        const after=reset?0:__privateChatLastId;
        const r=await api(`/api/chat/private/${__privateChatTarget}?after_id=${after}&_=${Date.now()}`);
        const box=$('privateChatMessages'); if (!box) return;
        const rows=r.rows||[];
        if (reset) box.innerHTML=rows.length?rows.map(privateChatRow).join(''):'<p class="muted" id="privateChatEmpty">Chưa có tin nhắn. Hãy bắt đầu cuộc trò chuyện.</p>';
        else if (rows.length) { $('privateChatEmpty')?.remove(); box.insertAdjacentHTML('beforeend',rows.map(privateChatRow).join('')); }
        if (rows.length) __privateChatLastId=Math.max(__privateChatLastId,...rows.map(x=>Number(x.id)||0));
        if (Number(r.latest_id)>__privateChatLastId) __privateChatLastId=Number(r.latest_id);
        if (rows.length||reset) box.scrollTop=box.scrollHeight;
        if (rows.length) loadPrivateChatContacts();
    } catch(e) { if(reset) toast(e.message,true); }
    finally { __privateChatLoading=false; }
}
async function sendPrivateChat() {
    if (!__privateChatTarget) return toast('Hãy chọn Đạo Hữu muốn chat.',true);
    const inp=$('privateChatInput'),txt=String(inp?.value||'').trim(); if(!txt)return;
    try { await api(`/api/chat/private/${__privateChatTarget}`,{method:'POST',body:JSON.stringify({noi_dung:txt})}); inp.value=''; await loadPrivateMessages(false); await loadPrivateChatContacts(); }
    catch(e){toast(e.message,true)}
}
setInterval(()=>{ if(!realtimeConnected() && !document.hidden && token && !$('privateChatDock')?.classList.contains('hidden')) { if(__privateChatTarget) loadPrivateMessages(false); else loadPrivateChatContacts(); } },3000);

async function pollPrivateMessageNotifications() {
    if (!token || document.hidden || __privateNotifyBusy || realtimeConnected()) return;
    if (__privateNotifyToken !== token) {
        __privateNotifyToken = token;
        __privateNotifySeen = new Map();
        __privateNotifyInitialized = false;
    }
    __privateNotifyBusy = true;
    try {
        const r = await api('/api/chat/private/contacts?_notify=' + Date.now());
        const rows = r.rows || [];
        if (!__privateNotifyInitialized) {
            rows.forEach(x => __privateNotifySeen.set(Number(x.user_id), Number(x.last_message_id || 0)));
            __privateNotifyInitialized = true;
            return;
        }
        for (const x of rows) {
            const uid = Number(x.user_id), cur = Number(x.last_message_id || 0), prev = Number(__privateNotifySeen.get(uid) || 0);
            if (cur > prev && Number(x.unread || 0) > 0) {
                const activelyReading = !$('privateChatDock')?.classList.contains('hidden') && Number(__privateChatTarget) === uid;
                if (!activelyReading) {
                    const preview = String(x.last_message || '').trim();
                    toast(`💬 Tin nhắn riêng từ ${x.ten}: ${preview.length > 80 ? preview.slice(0,80) + '…' : preview}`, false);
                }
            }
            __privateNotifySeen.set(uid, Math.max(prev, cur));
        }
    } catch (e) { /* notification polling must never interrupt gameplay */ }
    finally { __privateNotifyBusy = false; }
}
setInterval(pollPrivateMessageNotifications, 8000);
setTimeout(pollPrivateMessageNotifications, 1200);

async function openTradeCenter() { $('tradeCenter')?.classList.remove('hidden'); await loadTradeSessions(); }
function closeTradeCenter() { $('tradeCenter')?.classList.add('hidden'); }
function tradeStatusText(s) { return ({cho_phan_hoi:'⏳ Chờ phản hồi',dang_giao_dich:'🤝 Đang giao dịch',hoan_tat:'✅ Hoàn tất',tu_choi:'❌ Đã từ chối',da_huy:'🚫 Đã hủy',het_han:'⌛ Hết hạn'})[s]||s; }
async function sendTradeRequest(targetId,targetName=''){
    if(!Number(targetId))return;
    if(!(await ttConfirm({title:'Gửi yêu cầu giao dịch', message:`Gửi yêu cầu giao dịch tới ${targetName||'người chơi này'}?`, confirmText:'Gửi yêu cầu'})))return;
    try{const r=await api('/api/trade/request',{method:'POST',body:JSON.stringify({target_id:Number(targetId)})});toast(r.message);await openTradeCenter()}
    catch(e){toast(e.message,true)}
}
async function loadTradeSessions(){
    const box=$('tradeOfferList');if(!box||!token)return;
    try{
      const r=await api('/api/trade/sessions?_='+Date.now()),me=Number(player?.user_id),rows=(r.rows||[]).filter(x=>['cho_phan_hoi','dang_giao_dich'].includes(String(x.trang_thai||'')));
      const active=rows.find(x=>x.trang_thai==='dang_giao_dich');
      if(active){
        const activeId=Number(active.id);
        if(!$('tradeRoomModal')?.classList.contains('hidden')){__tradeSessionId=activeId;await loadTradeRoom();}
      }
      box.innerHTML=rows.length?rows.map(x=>{
        const incoming=Number(x.nguoi_2)===me,other=incoming?x.ten_1:x.ten_2,status=String(x.trang_thai||'');
        let actions='';
        if(status==='cho_phan_hoi'&&incoming)actions=`<button class="gold small" onclick="tradeRespond(${Number(x.id)},true)">Chấp nhận</button><button class="red small" onclick="tradeRespond(${Number(x.id)},false)">Từ chối</button>`;
        else if(status==='cho_phan_hoi'&&!incoming)actions=`<button class="ghost small" onclick="tradeLeavePending(${Number(x.id)})">Hủy yêu cầu</button>`;
        else if(status==='dang_giao_dich')actions=`<button class="gold small" onclick="openTradeRoom(${Number(x.id)})">Mở phòng giao dịch</button>`;
        return `<div class="trade-offer-card"><div><b>${incoming?'📥':'📤'} ${socialEsc(other||'Đạo Hữu')}</b><p>${tradeStatusText(status)}</p></div><div class="trade-card-actions">${actions}</div></div>`;
      }).join(''):'<p class="muted">Chưa có yêu cầu giao dịch nào.</p>';
    }catch(e){box.innerHTML=`<p class="muted">${socialEsc(e.message)}</p>`}
}
async function tradeRespond(id,accept){
    try{const r=await api(`/api/trade/${Number(id)}/${accept?'accept':'reject'}`,{method:'POST'});toast(r.message);if(accept)await openTradeRoom(id);await loadTradeSessions()}
    catch(e){toast(e.message,true)}
}
async function tradeLeavePending(id){
    try{const r=await api(`/api/trade/session/${Number(id)}/leave`,{method:'POST'});toast(r.message);await loadTradeSessions()}
    catch(e){toast(e.message,true)}
}
function ensureTradeRoomModal(){
    let modal=$('tradeRoomModal');
    if(modal) return modal;

    // Fallback V91: nếu trang HTML cũ chưa có modal (hoặc cache index cũ),
    // tự dựng phòng giao dịch để không phát sinh lỗi null/textContent.
    const wrap=document.createElement('div');
    wrap.id='tradeRoomModal';
    wrap.className='trade-room-modal hidden';
    wrap.setAttribute('aria-modal','true');
    wrap.setAttribute('role','dialog');
    wrap.innerHTML=`
      <div class="trade-backdrop"></div>
      <article class="glass panel trade-room-popup">
        <div class="section-title trade-room-title">
          <span>🤝 Phòng Giao Dịch</span>
          <button class="red small" onclick="leaveTradeRoom()">Thoát giao dịch</button>
        </div>
        <div id="tradeRoomStatus" class="mode-info">Đang đồng bộ phiên giao dịch...</div>
        <div class="trade-dual-grid">
          <section class="trade-side mine">
            <div class="trade-side-head"><b id="tradeMineName">Bạn</b><span id="tradeMineConfirm" class="trade-confirm-state">Chưa xác nhận</span></div>
            <div id="tradeMineItems" class="trade-drop-zone"><p class="muted">Chưa đặt vật phẩm.</p></div>
            <div class="trade-add-box">
              <select id="tradeItemSelect" onchange="syncTradeQuantityMax()"></select>
              <input id="tradeQuantity" type="number" min="1" value="1" inputmode="numeric">
              <button class="blue" onclick="tradeAddItem()">+ Đặt vào giao dịch</button>
            </div>
          </section>
          <section class="trade-side theirs">
            <div class="trade-side-head"><b id="tradeOtherName">Đối phương</b><span id="tradeOtherConfirm" class="trade-confirm-state">Chưa xác nhận</span></div>
            <div id="tradeOtherItems" class="trade-drop-zone"><p class="muted">Đối phương chưa đặt vật phẩm.</p></div>
          </section>
        </div>
        <div class="trade-warning">⚠️ Mọi thay đổi vật phẩm sẽ hủy xác nhận của cả hai bên. Chỉ khi cả hai cùng xác nhận thì vật phẩm mới được chuyển.</div>
        <div class="trade-room-actions">
          <button id="tradeConfirmBtn" class="gold" onclick="tradeConfirmSession()">✓ Xác nhận giao dịch</button>
          <button class="red" onclick="leaveTradeRoom()">Thoát & trả vật phẩm</button>
        </div>
      </article>`;
    document.body.appendChild(wrap);
    return wrap;
}

async function openTradeRoom(id){
    __tradeSessionId=Number(id);if(!__tradeSessionId)return;
    const modal=ensureTradeRoomModal();
    modal.classList.remove('hidden');
    document.body.classList.add('trade-room-open');
    await loadTradeInventory();
    await loadTradeRoom();
}
async function loadTradeInventory(){
    try{const r=await api('/api/trade/inventory?_='+Date.now());__tradeInventory=r.rows||[];const sel=$('tradeItemSelect');if(sel)sel.innerHTML=__tradeInventory.length?__tradeInventory.map(x=>`<option value="${socialEsc(x.vp_key)}">${socialEsc(x.ten)} · x${Number(x.so_luong).toLocaleString('vi-VN')}</option>`).join(''):'<option value="">Không có vật phẩm có thể giao dịch</option>';syncTradeQuantityMax()}
    catch(e){toast(e.message,true)}
}
function syncTradeQuantityMax(){const it=__tradeInventory.find(x=>String(x.vp_key)===String($('tradeItemSelect')?.value)),q=$('tradeQuantity');if(!q)return;q.max=String(Math.max(1,Number(it?.so_luong||1)));if(Number(q.value)>Number(q.max))q.value=q.max;if(it&&!it.stack){q.max='1';q.value='1'}}
function tradeItemCard(x,mine){return `<div class="trade-room-item"><div><b>${socialEsc(x.ten)}</b><small>x${Number(x.so_luong).toLocaleString('vi-VN')}${Number(x.do_tinh_khiet)>0?' · '+Number(x.do_tinh_khiet)+'%':''}</small></div>${mine?`<button class="red small" onclick="tradeRemoveItem(${Number(x.escrow_id)})">Lấy lại</button>`:''}</div>`}
async function loadTradeRoom(){
    if(!__tradeSessionId||__tradeRoomBusy)return;__tradeRoomBusy=true;
    try{
      const r=await api(`/api/trade/session/${__tradeSessionId}?_=${Date.now()}`),s=r.session;
      if(!s||s.status!=='dang_giao_dich'){if(s?.status==='hoan_tat')toast('Giao dịch đã hoàn tất.');$('tradeRoomModal')?.classList.add('hidden');document.body.classList.remove('trade-room-open');__tradeSessionId=0;await loadInventory();return}
      ensureTradeRoomModal();
      const mineName=$('tradeMineName'), otherName=$('tradeOtherName'), mineConfirm=$('tradeMineConfirm'), otherConfirm=$('tradeOtherConfirm');
      const mineItems=$('tradeMineItems'), otherItems=$('tradeOtherItems'), roomStatus=$('tradeRoomStatus');
      if(!mineName||!otherName||!mineConfirm||!otherConfirm||!mineItems||!otherItems||!roomStatus){
          throw new Error('Không thể khởi tạo giao diện phòng giao dịch. Hãy tải lại trang.');
      }
      mineName.textContent=s.me?.ten||'Bạn';otherName.textContent=s.other?.ten||'Đối phương';
      mineConfirm.textContent=s.my_confirmed?'✅ Đã xác nhận':'⏳ Chưa xác nhận';otherConfirm.textContent=s.other_confirmed?'✅ Đã xác nhận':'⏳ Chưa xác nhận';
      mineConfirm.classList.toggle('confirmed',!!s.my_confirmed);otherConfirm.classList.toggle('confirmed',!!s.other_confirmed);
      mineItems.innerHTML=(s.mine||[]).length?(s.mine||[]).map(x=>tradeItemCard(x,true)).join(''):'<p class="muted">Chưa đặt vật phẩm.</p>';
      otherItems.innerHTML=(s.theirs||[]).length?(s.theirs||[]).map(x=>tradeItemCard(x,false)).join(''):'<p class="muted">Đối phương chưa đặt vật phẩm.</p>';
      roomStatus.innerHTML=`Đang giao dịch với <b>${socialEsc(s.other?.ten||'Đạo Hữu')}</b> · ${s.my_confirmed?'Bạn đã xác nhận':'Bạn chưa xác nhận'} · ${s.other_confirmed?'Đối phương đã xác nhận':'Đang chờ đối phương'}`;
      const btn=$('tradeConfirmBtn');if(btn){btn.disabled=!!s.my_confirmed;btn.textContent=s.my_confirmed?'✓ Đã xác nhận':'✓ Xác nhận giao dịch'}
    }catch(e){toast(e.message,true)}finally{__tradeRoomBusy=false}
}
async function tradeAddItem(){
    const vp_key=$('tradeItemSelect')?.value,quantity=Number($('tradeQuantity')?.value||1);if(!__tradeSessionId||!vp_key)return toast('Không có vật phẩm có thể đặt.',true);
    try{await api(`/api/trade/session/${__tradeSessionId}/item`,{method:'POST',body:JSON.stringify({vp_key,quantity})});await loadTradeInventory();await loadTradeRoom();await loadInventory()}
    catch(e){toast(e.message,true)}
}
async function tradeRemoveItem(escrowId){try{await api(`/api/trade/session/${__tradeSessionId}/item/remove`,{method:'POST',body:JSON.stringify({escrow_id:Number(escrowId)})});await loadTradeInventory();await loadTradeRoom();await loadInventory()}catch(e){toast(e.message,true)}}
async function tradeConfirmSession(){if(!__tradeSessionId)return;try{const r=await api(`/api/trade/session/${__tradeSessionId}/confirm`,{method:'POST'});toast(r.message);if(r.completed){$('tradeRoomModal')?.classList.add('hidden');document.body.classList.remove('trade-room-open');__tradeSessionId=0;await loadInventory();await loadTradeSessions()}else await loadTradeRoom()}catch(e){toast(e.message,true)}}
async function leaveTradeRoom(){
    if(!__tradeSessionId){$('tradeRoomModal')?.classList.add('hidden');return}
    if(!(await ttConfirm({title:'Thoát giao dịch', message:'Toàn bộ vật phẩm chưa giao sẽ được trả về Giới Chỉ.', confirmText:'Thoát giao dịch', cancelText:'Ở lại', danger:true})))return;
    try{const r=await api(`/api/trade/session/${__tradeSessionId}/leave`,{method:'POST'});toast(r.message);$('tradeRoomModal')?.classList.add('hidden');document.body.classList.remove('trade-room-open');__tradeSessionId=0;await loadInventory();await loadTradeSessions()}
    catch(e){toast(e.message,true)}
}
let __tradeLastIncomingRequest=0;
async function pollTradeRealtime(){
  if(!token || document.hidden)return;
  try{
    const r=await api('/api/trade/sessions?_rt='+Date.now()),me=Number(player?.user_id),rows=(r.rows||[]).filter(x=>['cho_phan_hoi','dang_giao_dich'].includes(String(x.trang_thai||'')));
    const incoming=rows.find(x=>x.trang_thai==='cho_phan_hoi'&&Number(x.nguoi_2)===me);
    if(incoming&&Number(incoming.id)!==__tradeLastIncomingRequest){__tradeLastIncomingRequest=Number(incoming.id);toast(`🤝 ${incoming.ten_1} gửi yêu cầu giao dịch.`)}
    const active=rows.find(x=>x.trang_thai==='dang_giao_dich');
    if(active&&$('tradeRoomModal')?.classList.contains('hidden'))await openTradeRoom(Number(active.id));
    else if(__tradeSessionId&&!$('tradeRoomModal')?.classList.contains('hidden'))await loadTradeRoom();
    if(!$('tradeCenter')?.classList.contains('hidden'))await loadTradeSessions();
  }catch(e){}
}
setInterval(pollTradeRealtime,10000);
setTimeout(pollTradeRealtime,1400);
// ===== V48 HARD FIX: GIỚI CHỈ CHỈ HIỆN CHI TIẾT SAU KHI CLICK =====
loadInventory = async function () {
    if (!token) return;

    const grid = $('inventoryGrid');
    if (!grid) return;

    try {
        const r = await api('/api/inventory?_=' + Date.now());
        window.__inventoryItems = Array.isArray(r.items) ? r.items : [];

        if (!window.__inventoryItems.length) {
            grid.innerHTML = ttEmpty('Nhẫn Không Gian đang trống.', 'Vật phẩm rơi ra khi Lịch Luyện và đi Bí Cảnh.');
            return;
        }

        grid.innerHTML = window.__inventoryItems.map(i => {
            const equip = Number(i.type) >= 1 && Number(i.type) <= 6;

            const rawVpKey = i.vp_key ?? i.id ?? i.id_vp ?? '';
            const rawDetailKey = i.id ?? i.vp_key ?? i.id_vp ?? '';

            const vpKey = String(rawVpKey)
                .replace(/\\/g, '\\\\')
                .replace(/'/g, "\\'");

            const detailKey = String(rawDetailKey)
                .replace(/\\/g, '\\\\')
                .replace(/'/g, "\\'");

            let buttons = '';

            if (i.equipped) {
                buttons += `<button class="ghost small"
                    onclick="event.stopPropagation();unequipItem('${String(i.type).replace(/'/g, "\\'")}')">
                    Tháo
                </button>`;
            } else if (equip) {
                buttons += `<button class="blue small"
                    onclick="event.stopPropagation();equip('${vpKey}')">
                    Trang bị
                </button>`;
            }

            if (i.loai === 'dan_phuong' || i.loai === 'sach_ky_nang' || i.loai === 'trung_linh_thu' || i.is_pill || i.key === 'hoi_mau_dan') {
                buttons += `<button class="gold small"
                    onclick="event.stopPropagation();useInventoryItem('${vpKey}')">
                    Sử dụng
                </button>`;
            }

            if (typeof __cityLocation !== 'undefined' && __cityLocation) {
                buttons += `<button class="ghost small"
                    onclick="event.stopPropagation();sellInventoryItem('${vpKey}')">
                    Bán
                </button>`;
            }

            return `
                <div class="item inventory-clickable"
                     onclick="openInventoryDetail('${detailKey}')"
                     title="Bấm để xem chi tiết vật phẩm">

                    <div class="icon">${itemIcon(i.slot)}</div>

                    <h4>
                        ${alchemyEsc(i.ten || 'Vật phẩm')}
                        ${i.enhance ? ' +' + Number(i.enhance) : ''}
                    </h4>

                    <span style="color:${i.do_tinh_khiet_mau || '#f4f4f4'}">
                        ${alchemyEsc(i.pham_cap_ten || 'Chưa có phẩm cấp')}
                        · ${alchemyEsc(i.slot || '')}
                        · ${alchemyEsc(i.do_tinh_khiet_ten || '')}
                        ${Number(i.do_tinh_khiet || 0)}%
                    </span>

                    <footer>
                        <span>
                            ${i.equipped
                                ? '✅ Đang mặc'
                                : 'x' + Number(i.qty || 1).toLocaleString('vi-VN')}
                        </span>
                        <span>${buttons}</span>
                    </footer>
                </div>`;
        }).join('');

    } catch (e) {
        grid.innerHTML = `<p class="muted">${alchemyEsc(e.message || 'Không tải được Nhẫn Không Gian.')}</p>`;
    }
};

openInventoryDetail = function (itemKey) {
    const items = window.__inventoryItems || [];

    const it = items.find(x =>
        String(x.id ?? x.vp_key ?? x.id_vp) === String(itemKey)
    );

    if (!it) {
        console.warn('[INVENTORY] Không tìm thấy item:', itemKey, items);
        return toast('Không tìm thấy dữ liệu vật phẩm.', true);
    }

    __selectedInventoryItem = it;

    if ($('inventoryDetailTitle')) {
        $('inventoryDetailTitle').textContent =
            (it.ten || 'Vật phẩm') +
            (it.enhance ? ' +' + Number(it.enhance) : '');
    }

    const stat = [];

    if (Number(it.atk || 0))
        stat.push(`Chiến lực +${Math.floor(Number(it.atk)).toLocaleString('vi-VN')}`);

    if (Number(it.atk_percent || 0))
        stat.push(`Chiến lực +${Math.floor(Number(it.atk_percent))}%`);

    if (Number(it.def || 0))
        stat.push(`Phòng ngự +${Math.floor(Number(it.def)).toLocaleString('vi-VN')}`);

    if (Number(it.def_percent || 0))
        stat.push(`Phòng ngự +${Math.floor(Number(it.def_percent))}%`);

    if (Number(it.hp || 0))
        stat.push(`Khí huyết +${Math.floor(Number(it.hp)).toLocaleString('vi-VN')}`);

    if (Number(it.hp_percent || 0))
        stat.push(`Khí huyết +${Math.floor(Number(it.hp_percent))}%`);

    if (Number(it.speed || 0))
        stat.push(`Thân pháp +${Math.floor(Number(it.speed)).toLocaleString('vi-VN')}`);

    if (Number(it.may_man || 0))
        stat.push(`Khí vận +${Math.floor(Number(it.may_man)).toLocaleString('vi-VN')}`);

    const moTa = String(it.mo_ta || 'Vật phẩm chưa có mô tả.');

    let optionText = '';
    if (typeof optionLine === 'function') {
        optionText = String(optionLine(it) || '')
            .replace(/<[^>]*>/g, ' ')
            .replace(/\s+/g, ' ')
            .trim();
    }

    const extra = [];
    if (optionText) extra.push(optionText);
    else if (stat.length) extra.push(stat.join(' · '));

    if ($('inventoryDetailBody')) {
        $('inventoryDetailBody').innerHTML = `
            <b>
                ${socialEsc(it.pham_cap_ten || '')}
                ${it.do_tinh_khiet_ten ? ' · ' + socialEsc(it.do_tinh_khiet_ten) : ''}
                ${Number(it.do_tinh_khiet || 0) ? ' ' + Number(it.do_tinh_khiet || 0) + '%' : ''}
            </b>
            <br><br>
            ${socialEsc(moTa).replace(/\r?\n/g, '<br>')}
            <br><br>
            <span class="muted">
                ${socialEsc(extra.join(' · ') || 'Không có chỉ số cộng thêm')}
                <br>
                Số lượng: ${Number(it.qty || 1).toLocaleString('vi-VN')}
            </span>`;
    }

    if ($('discardInventoryBtn')) {
        $('discardInventoryBtn').classList.toggle(
            'hidden',
            !!it.equipped || Number(it.id_vp) === 900001
        );
    }

    $('inventoryDetailModal')?.classList.remove('hidden');
};

// ===== V50: CHAT TÔNG MÔN =====
function renderSectChatShell() {
    const box = $('sectChatPanel');
    if (!box || !sectData?.current) return;
    if (!box.dataset.ready) {
        box.dataset.ready = '1';
        box.innerHTML = `
            <h3 class="sub-title">💬 Chat Tông Môn</h3>
            <p class="muted">Chỉ thành viên của <b>${socialEsc(sectData.current.name)}</b> mới đọc và gửi được tin nhắn tại đây. Ban list toàn server được áp dụng tự động.</p>
            <div id="sectChatList" class="sect-chat-list"><p class="muted">Đang tải tin nhắn...</p></div>
            <div class="sect-chat-compose">
                <input id="sectChatInput" maxlength="300" placeholder="Nhắn với đồng môn..." onkeydown="if(event.key==='Enter'){event.preventDefault();sendSectChat()}">
                <button class="purple" onclick="sendSectChat()">Gửi</button>
            </div>`;
    }
}
async function loadSectChat() {
    if (!token || !sectData?.current || !$('sectChatList')) return;
    try {
        const r = await api('/api/chat/sect?_=' + Date.now());
        const rows = r.rows || [];
        $('sectChatList').innerHTML = rows.length ? rows.map(x => `
            <div class="sect-chat-row">
                <div><b>${socialEsc(x.ten || 'Đồng môn')}</b>${x.danh_hieu?.ten ? ` <small>[${socialEsc(x.danh_hieu.ten)}]</small>` : ''}</div>
                <p>${socialEsc(x.noi_dung || '')}</p>
                <small>${new Date(Number(x.created_at || 0)*1000).toLocaleString('vi-VN')}</small>
            </div>`).join('') : '<p class="muted">Tông Môn chưa có tin nhắn.</p>';
        $('sectChatList').scrollTop = $('sectChatList').scrollHeight;
    } catch (e) { $('sectChatList').innerHTML = `<p class="muted">${socialEsc(e.message)}</p>`; }
}
async function sendSectChat() {
    const input = $('sectChatInput'); const text = (input?.value || '').trim();
    if (!text) return;
    try {
        await api('/api/chat/sect', {method:'POST', body:JSON.stringify({noi_dung:text})});
        input.value=''; await loadSectChat();
    } catch (e) { toast(e.message, true); }
}

// ===== V50: SỰ KIỆN / ĐẤU GIÁ =====
let __eventTimer = null, __eventData = null, __auctionData = null;
function fmtEventCountdown(sec) {
    sec=Math.max(0,Number(sec||0)); const d=Math.floor(sec/86400),h=Math.floor(sec%86400/3600),m=Math.floor(sec%3600/60),s=Math.floor(sec%60);
    return `${d?d+' ngày ':''}${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`;
}
function startEventCountdown() {
    clearInterval(__eventTimer);
    __eventTimer=setInterval(()=>{
        if (!__eventData?.active) return;
        __eventData.remaining=Math.max(0,Number(__eventData.remaining||0)-1);
        if ($('eventCountdown')) $('eventCountdown').textContent=fmtEventCountdown(__eventData.remaining);
        if (__eventData.remaining<=0) { clearInterval(__eventTimer); loadEvents(); }
    },1000);
}
async function loadEvents() {
    if (!token) return;
    try {
        const r=await api('/api/events/current?_='+Date.now()); __eventData=r;
        const status=$('eventStatus'), content=$('eventContent'); if(!status||!content)return;
        if(!r.active){status.innerHTML='<b>🌿 Khoảng thời gian yên bình</b><br>Hiện không có sự kiện nào đang diễn ra.';content.innerHTML='';clearInterval(__eventTimer);return;}
        status.innerHTML=`<b>🎊 ${socialEsc(r.title)}</b><br>${socialEsc(r.message)}<br>Thời gian còn lại: <b id="eventCountdown">${fmtEventCountdown(r.remaining)}</b>`;
        if(r.key==='tu_luyen_chi_giang'){
            content.innerHTML=`<div class="event-buff-card"><h3>📖 Tu Luyện Chi Giảng</h3><p>Trong thời gian sự kiện, EXP nhận từ <b>Tu luyện và Bế Quan</b> tăng thêm <b>${Number(r.exp_bonus_percent||0)}%</b>.</p></div>`;
        } else if(r.key==='thien_kiep'){
            const count=Number(r.kill_count||0),target=Math.max(1,Number(r.kill_target||1)),pct=Math.min(100,count/target*100);
            content.innerHTML=`<div class="event-buff-card"><h3>⚡ Thiên Kiếp</h3><p>Toàn server đang bị giảm <b>${Number(r.cultivation_penalty_percent||0)}%</b> EXP từ <b>Tu luyện và Bế Quan</b>.</p><p>Cộng đồng cần hạ <b>${target.toLocaleString('vi-VN')} quái</b> để hóa giải Thiên Kiếp.</p><p>Tiến độ: <b>${count.toLocaleString('vi-VN')} / ${target.toLocaleString('vi-VN')}</b> (${pct.toFixed(2)}%).</p><div class="profession-progress"><i style="width:${pct}%"></i></div></div>`;
        } else if(r.key==='thien_dao_chi_cuong'){
            const req=(r.linh_can_yeu_cau_ten||[]).length?(r.linh_can_yeu_cau_ten||[]).join(' / '):'Tất cả võ giả';
            content.innerHTML=`<div class="event-buff-card"><h3>⚡ Thiên Đạo Chi Cường</h3><p>Đối tượng: <b>${socialEsc(req)}</b></p><p>ATK +${Number(r.atk_bonus_percent||0)}% · HP +${Number(r.hp_bonus_percent||0)}% · DEF +${Number(r.def_bonus_percent||0)}%</p><p class="${r.eligible?'ok':'muted'}">${r.eligible?'Bạn đang được Thiên Đạo gia trì.':'Linh Căn hiện tại của bạn không thuộc yêu cầu sự kiện.'}</p></div>`;
        } else if(r.key==='dau_gia_chi_hoi'){
            content.innerHTML=`<div class="event-buff-card"><h3>🔨 Đấu Giá Chi Hội</h3><p>Chỉ vật phẩm <b>Thượng phẩm trở lên</b>, không phải tiền tệ. Mỗi người tối đa 3 món đang đấu giá, mỗi món tồn tại 30 phút. Khi bán thành công, người bán nhận 90%, 10% là phí đấu giá.</p></div><div id="auctionUi"><p class="muted">Đang tải Đấu Giá...</p></div>`;
            await loadAuction();
        }
        startEventCountdown();
    } catch(e){ if($('eventStatus')) $('eventStatus').innerHTML=`<span class="muted">${socialEsc(e.message)}</span>`; }
}
function auctionMoney(v){return Number(v||0).toLocaleString('vi-VN')}
async function loadAuction(category=''){
    if(!$('auctionUi'))return;
    try{
        const r=await api('/api/auction'+(category?'?category='+encodeURIComponent(category):'')); __auctionData=r;
        const cats=['',...(r.categories||[])];
        const itemOpts=(r.my_items||[]).map(x=>`<option value="${socialEsc(x.vp_key)}">${socialEsc(x.ten)} x${x.qty} · giá sàn ${auctionMoney(x.start_price_base)} LT cơ sở</option>`).join('');
        const tabs=cats.map(c=>`<button class="ghost small" onclick="loadAuction('${String(c).replace(/'/g,"\\'")}')">${c?socialEsc(c):'Tất cả'}</button>`).join(' ');
        const listings=(r.listings||[]).map(x=>{const currencies=Number(x.required_currency_vp_id||0)?(r.currencies||[]).filter(c=>Number(c.vp_id)===Number(x.required_currency_vp_id)):(r.currencies||[]);const curOpts=currencies.map(c=>`<option value="${c.vp_id}">${socialEsc(c.name)} · có ${auctionMoney(c.amount)} · quy đổi x${c.rate}</option>`).join('');const forced=x.required_currency_vp_id?`<p class="history-loss"><b>Admin đăng bán:</b> bắt buộc trả bằng ${socialEsc(x.required_currency_name||'Nguyên Tinh')}.</p>`:'';return `<div class="auction-card"><h4>${socialEsc(x.ten_vat_pham)}</h4><p>${socialEsc(x.danh_muc)} · Người bán: ${socialEsc(x.nguoi_ban_ten)}</p><p>Giá hiện tại: <b>${auctionMoney(x.gia_hien_tai_base)} Linh Thạch cơ sở</b>${x.nguoi_tra_ten?` · cao nhất: ${socialEsc(x.nguoi_tra_ten)}`:''}</p>${forced}<p>Còn ${fmtEventCountdown(x.remaining)}</p><div class="auction-bid-row"><select id="aucCur_${x.id}">${curOpts}</select><input id="aucAmt_${x.id}" type="number" min="1" placeholder="Số tiền"><button class="gold small" onclick="bidAuction(${x.id})">Trả giá</button></div></div>`}).join('')||'<p class="muted">Chưa có vật phẩm nào được đấu giá.</p>';
        $('auctionUi').innerHTML=`<h3>Đăng vật phẩm</h3><div class="auction-create-row"><select id="auctionItem">${itemOpts||'<option value="">Không có vật phẩm Thượng phẩm phù hợp</option>'}</select><input id="auctionQty" type="number" min="1" value="1"><button class="purple" onclick="createAuction()" ${itemOpts?'':'disabled'}>Đăng đấu giá 30 phút</button></div><p class="muted"></p><div class="auction-tabs">${tabs}</div><div class="auction-grid">${listings}</div>`;
    }catch(e){$('auctionUi').innerHTML=`<p class="muted">${socialEsc(e.message)}</p>`}
}
async function createAuction(){const vp_key=$('auctionItem')?.value,quantity=Number($('auctionQty')?.value||1);if(!vp_key)return;try{const r=await api('/api/auction/create',{method:'POST',body:JSON.stringify({vp_key,quantity})});toast(r.message);await loadAuction()}catch(e){toast(e.message,true)}}
async function bidAuction(id){const currency_vp_id=Number($(`aucCur_${id}`)?.value||0),amount=Number($(`aucAmt_${id}`)?.value||0);if(amount<1)return toast('Hãy nhập số tiền trả giá.',true);try{const r=await api('/api/auction/bid',{method:'POST',body:JSON.stringify({auction_id:id,currency_vp_id,amount})});toast(r.message);await refresh();await loadAuction()}catch(e){toast(e.message,true)}}

// Thông báo sự kiện toàn server: kiểm tra định kỳ, mỗi đợt chỉ toast một lần.
let __lastEventAnnouncement='';
async function pollGlobalEventAnnouncement(){
    if(!token || document.hidden)return;
    try{
        const r=await api('/api/events/current?_='+Date.now());
        if(!r.active){__lastEventAnnouncement='';return;}
        const key=`${r.key}:${r.start_at}:${r.end_at}`;
        if(key!==__lastEventAnnouncement){
            __lastEventAnnouncement=key;
            toast(`🎊 ${r.title} đã bắt đầu! Còn ${fmtEventCountdown(r.remaining)}.`);
        }
    }catch(e){}
}
setInterval(pollGlobalEventAnnouncement,30000);
setTimeout(pollGlobalEventAnnouncement,2500);


setInterval(() => { if (player) renderCultivateCountdown(); }, 1000);


// ===== V80 · Hướng dẫn theo tài khoản + tutorial nhiệm vụ cốt truyện =====
const STORY_TUTORIAL = [
 {id:'story_open', title:'Lộ Trình Nhập Môn', text:'Mở Nhiệm Vụ để xem chương hiện tại, mục tiêu, tiến độ và phần thưởng. Hãy đi theo thứ tự để mở dần các hệ thống.', selector:'.nav[data-page="quests"]', page:'quests'},
 {id:'story_lingcan', title:'Thức tỉnh Linh Căn', text:'Linh Căn chỉ thức tỉnh một lần và quyết định các hệ bạn sở hữu. Ngoài màn hình chỉ hiện tên hệ như Hỏa · Thổ · Kim; bấm vào dòng Linh Căn để xem phẩm và độ tinh khiết từng hệ.', selector:'.nav[data-page="home"]', page:'home'},
 {id:'story_thechat', title:'Thức tỉnh & Tiến hóa Thể Chất', text:'Thể Chất thức tỉnh lần đầu một lần, sau đó có thể tiến hóa theo nhánh khi đủ Cảnh Giới, vật phẩm và Công Pháp. Tiến hóa reset Tu Vi về đầu nhưng Thể Chất cũ vẫn được sở hữu và có thể chuyển đổi miễn phí.', selector:'#awakenTheChat, #theChatInfo, [onclick*="TheChat"]', page:'home'},
 {id:'story_cultivate', title:'Tu luyện và đột phá', text:'Tu luyện nhận Tu Vi; đủ mốc sẽ Thăng Tầng hoặc Đột Phá. Đan phá cảnh cộng tỷ lệ cho đột phá sang cảnh giới kế tiếp nhưng không tác dụng với Độ Kiếp.', selector:'.cultivate-action-btn', page:'home'},
 {id:'story_fight', title:'Lịch Luyện và rèn kỹ năng', text:'Chọn bản đồ và yêu thú phù hợp. Khi dùng kỹ năng trong Lịch Luyện, Bí Cảnh hoặc PvP, kỹ năng nhận EXP/Thuần Thục và Công Pháp liên quan cũng tăng tiến độ.', selector:'.nav[data-page="fight"]', page:'fight'},
 {id:'story_inventory', title:'Giới Chỉ theo từng nhóm', text:'Giới Chỉ có các tab Đan, Trang bị, Dược liệu, Khoáng vật, Tiền và Khác. Thẻ ngoài danh sách chỉ hiển thị ngắn gọn; bấm vật phẩm mới mở chi tiết và thao tác.', selector:'.nav[data-page="inventory"]', page:'inventory'},
 {id:'story_skill', title:'Kỹ Năng · Độ Thuần Thục', text:'Trong Động Phủ mở Kỹ Năng. Có 4 loại: Chủ Động, Bị Động, Tâm Pháp, Thần Thông. Bấm tên ngắn để bung chi tiết; tăng Lv/Thuần Thục bằng chiến đấu và lĩnh ngộ.', selector:'#page-cultivate button[onclick*="openSkillLoadout"]', page:'cultivate'},
 {id:'story_manual', title:'Công Pháp · Cây Lĩnh Ngộ', text:'Mở Công Pháp để xem tầng, EXP và cây kỹ năng. Điểm Lĩnh Ngộ dùng để mở node; node có thể yêu cầu tầng Công Pháp và kỹ năng tiền đề. Chỉ một Công Pháp được kích hoạt làm Công Pháp chính.', selector:'#page-cultivate button[onclick*="openCongPhap"]', page:'cultivate'},
 {id:'story_kyngo', title:'Kỳ Ngộ · Thiên Mệnh', text:'Kỳ Ngộ là sự kiện động xuất hiện trong hành trình. Cơ Duyên tăng khả năng gặp cơ hội tốt; Khí Vận là thiên vận lâu dài; Nghiệp Lực sinh từ lựa chọn và có thể mở cả cơ duyên Ma Đạo. Một số Kỳ Ngộ có chuỗi tái ngộ.', selector:'#page-cultivate button[onclick*="openKyNgoCenter"]', page:'cultivate'},
 {id:'story_thanhon', title:'Thần Hồn · Thần Thức', text:'Đạt Thần Du để khai mở Thức Hải. Luyện Thần tăng EXP Thần Hồn và Thần Thức; nâng cấp Thần Hồn tăng chỉ số chiến đấu, hỗ trợ Phá Cảnh và giảm nguy cơ Tâm Ma.', selector:'#page-cultivate button[onclick*="openThanHonCenter"]', page:'cultivate'},
 {id:'story_skillbook', title:'Skill Book đã đổi vai trò', text:'Sách kỹ năng lần đầu dùng để lĩnh ngộ kỹ năng. Nếu đã biết kỹ năng, sách trùng chuyển thành EXP/Thuần Thục thay vì học lặp vô nghĩa.', selector:'.nav[data-page="inventory"]', page:'inventory'},
 {id:'story_alchemy', title:'Luyện Đan và công thức đã biết', text:'Trong Luyện Đan, mục Công thức đan đã biết là tab đóng/mở. Mỗi đan chỉ hiện tên; bấm vào mới thấy thứ tự nguyên liệu, tác dụng, tỷ lệ thành đan và tỷ lệ nổ lò.', selector:'#page-cultivate button[onclick*="openAlchemy"]', page:'cultivate'},
 {id:'story_city', title:'Vào Thành và cửa hàng', text:'Ở khu vực an toàn có thể Vào Thành. Tàng Kinh Các liên quan Công Pháp/Kỹ Năng; Đan Các bán Đan Phương; các quầy khác cung cấp trang bị, nguyên liệu và dịch vụ chế tạo.', selector:'.nav[data-page="city"], [data-page="city"], button[onclick*="city"]'},
 {id:'story_claim', title:'Nhận thưởng và tiếp tục', text:'Khi đủ tiến độ, quay lại Nhiệm Vụ để nhận thưởng và mở bước kế tiếp. Nếu quên cơ chế nào, dùng nút Hướng dẫn tân thủ và chọn đúng menu để xem lại.', selector:'.nav[data-page="quests"]', page:'quests'}
];

let __storyTutorialIndex=0, __storyTutorialRunning=false;

function findVisibleSelector(selector){
    if(window.ttRevealForSelector) ttRevealForSelector(selector);
    for(const s of String(selector||'').split(',')){
        if(!s.trim()) continue;
        let all=[];
        try{ all=[...document.querySelectorAll(s.trim())]; }catch(e){ continue; }
        const el=all.find(x=>x.offsetParent!==null);
        if(el) return el;
    }
    return null;
}
function openTutorialPage(page){
    if(!page) return;
    try { openPage(page); } catch(e) {}
}
function storyTutorialStop(done=true){
    __storyTutorialRunning=false;
    tutorialClearTarget();
    if(__tutorialMode==='story'){ __tutorialRunning=false; __tutorialMode=null; }
    const root=$('newbieTutorial'); if(root) root.classList.add('hidden');
    if(done) tutorialSet('story_done',true);
}
function renderStoryTutorial(){
    if(!__storyTutorialRunning || __tutorialMode!=='story') return;
    tutorialClearTarget();
    const s=STORY_TUTORIAL[__storyTutorialIndex];
    if(!s) return storyTutorialStop(true);
    tutorialMarkSeen(s.id);
    if(s.page) openTutorialPage(s.page);
    setTimeout(()=>{
        if(!__storyTutorialRunning) return;
        let target=findVisibleSelector(s.selector);
        __tutorialSelector=target ? s.selector : null;
        if(!target){
            // Fallback an toàn trên mobile/DOM khác: dùng nút Nhiệm Vụ hoặc vùng main.
            target=findVisibleSelector('.nav[data-page="quests"], #main, main, .content');
        }
        if(!target){ setTimeout(renderStoryTutorial,350); return; }
        __tutorialTarget=target;
        target.classList.add('tutorial-target-active');
        target.scrollIntoView({behavior:'smooth',block:'center',inline:'nearest'});
        const root=$('newbieTutorial'); if(root) root.classList.remove('hidden');
        $('tutorialTitle').textContent=`📜 ${s.title}`;
        $('tutorialText').textContent=s.text;
        $('tutorialProgress').textContent=`${__storyTutorialIndex+1}/${STORY_TUTORIAL.length}`;
        $('tutorialProgress')?.parentElement?.querySelector('.basic-tutorial-nav')?.classList.add('hidden');
        $('tutorialProgress')?.parentElement?.querySelector('.function-guide-nav')?.classList.add('hidden');
        // During replay/story mode, bubble gets explicit navigation controls.
        const actions=$('tutorialProgress')?.parentElement;
        if(actions){
            let nav=actions.querySelector('.story-tutorial-nav');
            if(!nav){
                nav=document.createElement('span');
                nav.className='story-tutorial-nav';
                nav.innerHTML='<button class="ghost small" onclick="storyTutorialPrev()">←</button> <button class="gold small" onclick="storyTutorialNext()">Tiếp →</button>';
                actions.insertBefore(nav, actions.lastElementChild);
            }
            nav.classList.remove('hidden');
        }
        setTimeout(tutorialPosition,120); setTimeout(tutorialPosition,320); setTimeout(tutorialPosition,650);
    },180);
}
function startStoryTutorial(fromStart=true){
    // Không dùng tutorialFinish() ở đây: hàm đó đánh dấu tutorial cơ bản là hoàn tất.
    // Chuyển mode sạch để Story không bị tutorialOnPageOpened tự tăng bước ngoài ý muốn.
    if(__tutorialMode==='function') stopFunctionGuide();
    if(__tutorialMode==='basic'){
        tutorialClearTarget();
        __tutorialRunning=false;
        const root=$('newbieTutorial'); if(root) root.classList.add('hidden');
    }
    __storyTutorialRunning=true;
    __tutorialRunning=true;
    __tutorialMode='story';
    __storyTutorialIndex=fromStart?0:Math.max(0,Number(tutorialGet('story_step',0)));
    renderStoryTutorial();
}
function storyTutorialNext(){
    if(!__storyTutorialRunning) return;
    __storyTutorialIndex++;
    tutorialSet('story_step',__storyTutorialIndex);
    if(__storyTutorialIndex>=STORY_TUTORIAL.length){
        storyTutorialStop(true); toast('📜 Đã xem hết hướng dẫn nhiệm vụ cốt truyện.'); return;
    }
    renderStoryTutorial();
}
function storyTutorialPrev(){
    if(!__storyTutorialRunning) return;
    __storyTutorialIndex=Math.max(0,__storyTutorialIndex-1);
    tutorialSet('story_step',__storyTutorialIndex);
    renderStoryTutorial();
}

const BASIC_GUIDE_REPLAY = [
 ['basic_0','Nhiệm Vụ','Theo Lộ Trình Nhập Môn để mở dần hệ thống và nhận phần thưởng.'],
 ['basic_1','Nhân Vật','Xem cảnh giới, chỉ số; bấm Linh Căn/Thể Chất để xem chi tiết.'],
 ['basic_2','Tu Luyện','Nhận Tu Vi, Thăng Tầng/Đột Phá; Độ Kiếp là cơ chế riêng.'],
 ['basic_3','Lịch Luyện','Đánh yêu thú, kiếm tài nguyên và tăng EXP/Thuần Thục kỹ năng.'],
 ['basic_4','Giới Chỉ','Lọc vật phẩm theo tab; bấm vật phẩm mới xem chi tiết và thao tác.'],
 ['basic_5','Động Phủ','Trung tâm Kỹ Năng, Công Pháp, Bế Quan và các nghề chế tạo.'],
 ['basic_6','Kỹ Năng','4 loại kỹ năng; rèn Lv, EXP, Thuần Thục, Lĩnh Ngộ, nhánh và combo.'],
 ['basic_7','Công Pháp','Tăng tầng Công Pháp, chọn Công Pháp chính và mở cây bằng Điểm Lĩnh Ngộ.'],
 ['basic_8','Kỳ Ngộ','Gặp sự kiện động, lựa chọn nhân quả và theo dõi Cơ Duyên · Khí Vận · Nghiệp Lực.'],
 ['basic_9','Thần Hồn','Đạt Thần Du để mở Thần Hồn · Thần Thức; Luyện Thần, thăm dò và nâng cấp Thức Hải để nhận bonus lâu dài.']
];

const FUNCTION_GUIDES = [
 {
  key:'home', icon:'/static/assets/menu/nhan-vat.webp', title:'Nhân Vật', page:'home',
  text:'Trung tâm xem cảnh giới, căn cốt và sức mạnh thực tế của nhân vật.',
  items:[
   {title:'Tổng quan chỉ số',text:'Xem cảnh giới, Tu Vi, HP, Nội năng, Chiến lực, Phòng ngự, Thân pháp, bạo kích, may mắn chiến đấu và các bonus hiện hành.',selector:'#page-home .stats, #page-home .profile'},
   {title:'Linh Căn hiển thị gọn',text:'Sau thức tỉnh, ngoài hồ sơ chỉ hiện các hệ đang có như Hỏa · Thổ · Kim. Bấm vào dòng Linh Căn để xem phẩm, độ tinh khiết từng hệ và tốc độ tu luyện.',selector:'#linhCanInfo, [onclick*="LinhCan"], [onclick*="linhCan"]'},
   {title:'Thể Chất · Tiến hóa',text:'Sau khi thức tỉnh, bấm tên Thể Chất để xem buff/debuff, các Thể Chất đã sở hữu và nhánh tiến hóa. Mỗi nhánh có điều kiện riêng về Cảnh Giới, vật phẩm và Công Pháp; tiến hóa reset Tu Vi về đầu, còn chuyển đổi Thể Chất đã sở hữu không ảnh hưởng Tu Vi.',selector:'#theChatInfo, [onclick*="TheChat"], [onclick*="theChat"]'},
   {title:'Hiển thị Căn Cốt',text:'Có thể bật/tắt phần Linh Căn + Thể Chất hiển thị trực tiếp trên hồ sơ để giao diện gọn hơn; dữ liệu nhân vật không bị mất.',selector:'#rootProfileToggle, #canCotToggle, [onclick*="toggleRoot"]'},
   {title:'Tiến độ cảnh giới',text:'Thanh Tu Vi cho biết tiến độ tầng hiện tại. Khi đủ mốc sẽ Thăng Tầng hoặc Đột Phá. Đan phá cảnh tăng tỷ lệ đột phá thường nhưng không ảnh hưởng Độ Kiếp.',selector:'#page-home .realm-box'},
   {title:'Lịch Luyện',text:'Dùng Lịch Luyện để đánh yêu thú, nhận vật phẩm và rèn Kỹ Năng. Kỹ năng dùng trong chiến đấu sẽ nhận EXP/Thuần Thục.',selector:'#page-home button[onclick*="openPage(\'fight\')"]'},
   {title:'Đối Chiến / Bí Cảnh',text:'PvP và Bí Cảnh dùng cùng hệ Kỹ Năng mới: cooldown, hiệu ứng, combo và tiến độ rèn kỹ năng đều có ý nghĩa.',selector:'#page-home button[onclick*="startPvpSearch"], #page-home button[onclick*="dungeon"]'},
   {title:'Tông Môn và xã giao',text:'Tông Môn, chat và các quan hệ người chơi giúp mở thêm hoạt động, giao dịch và quyền lợi tập thể.',selector:'#page-home button[onclick*="sect"], #page-home button[onclick*="worldchat"]'}
  ]
 },

 {
  key:'quests', icon:'/static/assets/menu/nhiem-vu.webp', title:'Nhiệm Vụ', page:'quests',
  text:'Theo dõi nhiệm vụ cốt truyện và Lộ Trình Nhập Môn.',
  items:[
   {title:'Chương nhiệm vụ',text:'Mỗi chương gồm các nhiệm vụ theo thứ tự. Hãy hoàn thành nhiệm vụ đang mở trước để tiếp tục cốt truyện.',selector:'#page-quests .quest-chapter, #page-quests .panel, #page-quests article'},
   {title:'Mục tiêu',text:'Đọc kỹ hành động cần làm: Tu luyện, Lịch Luyện, thu thập, Luyện Đan, Luyện Khí, trang bị hoặc các chức năng khác.',selector:'#page-quests .quest-card, #page-quests .mode-info'},
   {title:'Tiến độ',text:'Tiến độ nhiệm vụ được cập nhật tự động khi bạn thực hiện đúng hành động. Một số nhiệm vụ yêu cầu thành công, một số chỉ cần thực hiện.',selector:'#page-quests progress, #page-quests .progress, #page-quests .quest-card'},
   {title:'Phần thưởng',text:'Khi đủ tiến độ hãy nhận thưởng. Phần thưởng có thể gồm Linh Thạch, vật phẩm, đan dược, đan phương hoặc nguyên liệu.',selector:'#page-quests button:not([disabled]), #page-quests .quest-card'}
  ]
 },
 {
  key:'welfare', icon:'/static/assets/menu/phuc-loi.webp', title:'Phúc Lợi', page:'welfare',
  text:'Nơi nhận các phần thưởng miễn phí và hoạt động hằng ngày.',
  items:[
   {title:'Nhiệm vụ hằng ngày',text:'Hoàn thành các hoạt động được yêu cầu mỗi ngày để nhận phần thưởng tương ứng.',selector:'#page-welfare h3:nth-of-type(1), #page-welfare .daily-quest-list'},
   {title:'Điểm danh 30 ngày',text:'Mỗi ngày đăng nhập và điểm danh để nhận mốc quà. Chu kỳ quay lại ngày 1 sau ngày 30.',selector:'#checkinBtn'},
   {title:'Giftcode',text:'Nhập mã Giftcode hợp lệ để nhận quà. Mỗi mã có thể có giới hạn lượt dùng hoặc điều kiện riêng.',selector:'#page-welfare button[onclick*="redeemGiftcode"]'}
  ]
 },
 {
  key:'events', icon:'/static/assets/menu/su-kien.webp', title:'Sự Kiện', page:'events',
  text:'Theo dõi các sự kiện toàn server và hiệu ứng đang hoạt động.',
  items:[
   {title:'Sự kiện đang chạy',text:'Xem tên sự kiện, thời gian còn lại và hiệu ứng tác động lên toàn bộ server.',selector:'#page-events .event-card, #page-events .mode-info, #page-events article'},
   {title:'Tu Luyện Chi Giảng',text:'Khi sự kiện này bật, EXP Tu luyện/Bế Quan được tăng theo phần trăm Admin cấu hình.',selector:'#page-events .event-card, #page-events article'},
   {title:'Thiên Kiếp',text:'Trong Thiên Kiếp, EXP Tu luyện có thể bị giảm. Toàn server cần cùng tiêu diệt đủ số quái để kết thúc sớm.',selector:'#page-events .event-card, #page-events article'},
   {title:'Tiến độ cộng đồng',text:'Một số sự kiện có mục tiêu chung toàn server. Theo dõi số lượng đã hoàn thành và mốc còn thiếu.',selector:'#page-events progress, #page-events .progress, #page-events .mode-info'}
  ]
 },
 {
  key:'cultivate', icon:'/static/assets/menu/dong-phu.webp', title:'Động Phủ', page:'cultivate', entrySelector:'.nav[data-page="cultivate"]', entryText:'Nhấn Động Phủ ở menu bên trái để mở khu vực tu luyện và các chức năng phát triển.',
  text:'Trung tâm phát triển lâu dài: Kỹ Năng, Công Pháp, Bế Quan, Luyện Đan, Luyện Khí và trang bị.',
  items:[
   {title:'Tu Tiên Chỉ Dẫn',text:'Dùng nút Hướng dẫn trong Động Phủ hoặc trên thanh trên cùng để đọc lại cơ chế bất kỳ lúc nào.',selector:'#page-cultivate .dong-phu-guide-panel .section-title, #newbieGuideBtn'},
   {title:'Hành Trình Khởi Đạo · 20 phút',text:'6 mốc đầu game mở lần lượt ở phút 2/5/8/12/16/20. Mỗi mốc vừa cần đủ thời gian vừa phải hoàn thành hành động cốt lõi; nhận thưởng ngay trong Động Phủ.',selector:'#khoiDaoSummary'},
   {title:'Kỳ Ngộ · Thiên Mệnh',text:'Theo dõi Cơ Duyên, Khí Vận và Nghiệp Lực tại Động Phủ. Kỳ Ngộ có thể tự xuất hiện sau hành động gameplay thật; bấm lựa chọn để nhận kết quả và tạo nhân quả tiếp theo.',selector:'.ky-ngo-destiny-panel .section-title'},
   {title:'Đạo Tâm · Tâm Ma · Thiên Kiếp',text:'Đạo Tâm ảnh hưởng Phá Cảnh và nguy cơ Tâm Ma. Khi gặp Tâm Ma hoặc Thiên Kiếp, xử lý mini-game tương ứng trước khi hoàn tất đột phá.',selector:'#page-cultivate button[onclick*="openDaoTamCenter"]'},
   {title:'Thần Hồn · Thần Thức',text:'Từ Thần Du, Thức Hải tự khai mở. Luyện Thần tiêu Nội Năng để tăng EXP/Thần Thức; Thần Thức Thăm Dò tìm tài nguyên và cơ duyên; nâng cấp Thần Hồn cộng Công, Thủ, HP, May mắn và hỗ trợ Phá Cảnh.',selector:'#page-cultivate button[onclick*="openThanHonCenter"]'},
   {title:'Kỹ Năng · 4 loại',text:'Trong Động Phủ mở Kỹ Năng: Chủ Động dùng trực tiếp, Bị Động tự kích hoạt, Tâm Pháp tạo nền build và Thần Thông là kỹ năng cao cấp. Slot mở dần theo cảnh giới.',selector:'#page-cultivate button[onclick*="openSkillLoadout"]'},
   {title:'Tab Kỹ Năng',text:'Chuyển giữa Chủ Động, Bị Động, Tâm Pháp và Thần Thông. Mỗi tab hiển thị số đã trang bị / giới hạn hiện tại.',selector:'.v68-skill-tabs',prepare:'skill'},
   {title:'Tên ngắn · bấm để mở',text:'Danh sách Kỹ Năng mặc định chỉ hiện tên ngắn, hệ, loại, phẩm và cấp. Bấm một dòng mới mở EXP, Thuần Thục, hiệu ứng, combo và thao tác.',selector:'.v68-skill-accordion',prepare:'skill'},
   {title:'EXP và Độ Thuần Thục',text:'Dùng kỹ năng trong Lịch Luyện, Bí Cảnh hoặc PvP để nhận EXP và Thuần Thục. Lv tăng sức mạnh cơ bản; Thuần Thục mở các mốc Lĩnh Ngộ.',selector:'.v68-skill-progress-grid',prepare:'skill',openFirst:'skill'},
   {title:'5 bậc Lĩnh Ngộ',text:'Kỹ năng tiến từ Nhập Môn → Tiểu Thành → Đại Thành → Viên Mãn → Phản Phác Quy Chân. Lĩnh Ngộ cần đủ điều kiện theo cấu hình.',selector:'.v68-skill-detail-actions',prepare:'skill',openFirst:'skill'},
   {title:'Nhánh phát triển',text:'Khi đạt mốc cho phép, có thể chọn một nhánh phát triển vĩnh viễn cho kỹ năng. Hãy đọc kỹ trước khi xác nhận.',selector:'.v68-skill-detail-actions',prepare:'skill',openFirst:'skill'},
   {title:'Hiệu ứng và Combo',text:'Kỹ năng có thể gây Thiêu Đốt, Hàn Khí/Đóng Băng, Trúng Độc, Phá Giáp, Kiếm Ấn, Choáng… Combo phụ thuộc hệ và thứ tự dùng chiêu.',selector:'.v68-skill-mechanics',prepare:'skill',openFirst:'skill'},
   {title:'Linh Căn + Thể Chất + Công Pháp',text:'Hiệu quả kỹ năng có thể được cộng/trừ bởi Linh Căn, Thể Chất và bonus Công Pháp. Build nhân vật vì vậy không chỉ dựa vào trang bị.',selector:'.v68-skill-stats',prepare:'skill',openFirst:'skill'},
   {title:'Skill Book',text:'Sách kỹ năng lần đầu dùng để lĩnh ngộ. Nếu đã biết kỹ năng, sách trùng chuyển thành EXP/Thuần Thục.',selector:'#skillLoadoutModal',prepare:'skill'},
   {title:'Công Pháp · tên ngắn',text:'Danh sách Công Pháp mặc định chỉ hiện tên ngắn, hệ, tầng và số kỹ năng. Bấm vào mới mở mô tả, EXP, bonus và cây Lĩnh Ngộ.',selector:'#page-cultivate button[onclick*="openCongPhap"]'},
   {title:'Công Pháp chính',text:'Chỉ một Công Pháp được kích hoạt làm Công Pháp chính và cung cấp bonus trực tiếp cho kỹ năng liên quan.',selector:'#congPhapSummary, #congPhapContent',prepare:'congphap'},
   {title:'Cây Lĩnh Ngộ Công Pháp',text:'Dùng Điểm Lĩnh Ngộ để mở node. Node có thể yêu cầu tầng Công Pháp, kỹ năng tiền đề và số điểm nhất định.',selector:'.v68-manual, #congPhapContent',prepare:'congphap'},
   {title:'Danh Hiệu',text:'Xem và trang bị Danh Hiệu để nhận hiệu ứng tương ứng.',selector:'#toggleTitleListBtn'},
   {title:'Hiệu lực Linh Đan',text:'Theo dõi các buff đan dược đang còn thời gian hiệu lực.',selector:'#page-cultivate button[onclick*="toggleGlobalPillBuffs"]'},
   {title:'Bế Quan',text:'Bế Quan tích lũy Tu Vi theo thời gian. Bế Quan và các mốc tu luyện cao có thể đóng góp tiến độ vào hệ Công Pháp/Lĩnh Ngộ theo cấu hình.',selector:'#page-cultivate button[onclick*="startRetreat"]'},
   {title:'Bài trí Động Phủ',text:'Đặt vật phẩm Động Phủ để nhận bonus lâu dài như tăng hiệu quả Bế Quan.',selector:'#page-cultivate button[onclick*="openDongPhuDecor"]'},
   {title:'Luyện Đan',text:'Chọn Lò Đan, Trận Pháp và thảo dược đúng thứ tự. Mục Công thức đan đã biết là accordion: bấm tên đan mới hiện nguyên liệu, tác dụng, tỷ lệ thành đan và nổ lò.',selector:'#page-cultivate button[onclick*="openAlchemy"]'},
   {title:'Luyện Khí',text:'Dùng Lò Luyện Khí, bản vẽ, trận pháp và khoáng vật để chế tạo trang bị/pháp bảo.',selector:'#page-cultivate button[onclick*="openForging"]'},
   {title:'Cường Hóa / Tiến Hóa',text:'Cường Hóa tăng cấp trang bị; Tiến Hóa nâng chất lượng khi đủ điều kiện và nguyên liệu.',selector:'#page-cultivate button[onclick*="openForgeEnhancePanel"], #page-cultivate button[onclick*="openForgeEvolutionPanel"]'}
  ]
 },

 {
  key:'fight', icon:'/static/assets/menu/lich-luyen.webp', title:'Lịch Luyện', page:'fight',
  text:'Di chuyển giữa các khu vực, chiến đấu với yêu thú và rèn Kỹ Năng.',
  items:[
   {title:'Vị trí hiện tại',text:'Kiểm tra bản đồ đang đứng. Một số chức năng như Vào Thành chỉ khả dụng tại khu an toàn.',selector:'#currentMap'},
   {title:'Chọn Thế Giới / Khu Vực',text:'Mở cây bản đồ và chọn nơi phù hợp với cảnh giới/sức mạnh.',selector:'#worldMapTree'},
   {title:'Chọn yêu thú',text:'Xem HP, cảnh giới và phần thưởng của quái trước khi bắt đầu.',selector:'#mapDetail button, #mapDetail .monster-card, #mapDetail'},
   {title:'Đánh thường và Kỹ Năng',text:'Battle Popup cho phép đánh thường, dùng kỹ năng đã trang bị và đan dược cho phép. Kỹ năng có Nội năng, cooldown và điều kiện riêng.',selector:'#combatModal, #battleModal, #mapDetail'},
   {title:'Rèn Kỹ Năng khi chiến đấu',text:'Mỗi lần dùng kỹ năng hợp lệ sẽ đóng góp EXP/Thuần Thục và tiến độ Công Pháp liên quan. Hãy dùng nhiều kỹ năng thay vì chỉ đánh thường.',selector:'#combatModal, #battleModal'},
   {title:'Hiệu ứng / Combo',text:'Theo dõi trạng thái mục tiêu và thứ tự chiêu để kích hoạt combo hệ. Một số combo tăng sát thương hoặc tạo khống chế.',selector:'#combatModal, #battleModal'}
  ]
 },

 {
  key:'resources', icon:'/static/assets/menu/san-vat.webp', title:'Sản Vật', page:'resources',
  text:'Tìm Thảo Dược và Khoáng Vật phục vụ chế tạo.',
  items:[
   {title:'Cấp nghề Sản Vật',text:'Theo dõi cấp nghề, EXP nghề và sản lượng hiện tại.',selector:'#resourceLevel, #resourceExp'},
   {title:'Khu vực tìm kiếm',text:'Hai khu vực tự thay đổi theo Tu Vi để phù hợp với cấp độ nhân vật.',selector:'#resourceStatus'},
   {title:'Thảo Dược',text:'Tìm thảo dược dùng cho Luyện Đan và nhiệm vụ. Mỗi lượt tìm kiếm cần thời gian cố định.',selector:'#resourceCards'},
   {title:'Khoáng Vật',text:'Tìm khoáng vật dùng cho Luyện Khí, Cường Hóa và các công thức khác.',selector:'#resourceCards'},
   {title:'Linh Thú hỗ trợ',text:'Nếu chức năng cho phép, chọn Linh Thú phù hợp để hỗ trợ hoạt động Sản Vật.',selector:'#resourceCards, #resourceStatus'}
  ]
 },
 {
  key:'pets', icon:'/static/assets/menu/linh-thu.webp', title:'Linh Thú', page:'pets',
  text:'Ấp, nuôi và quản lý Linh Thú đồng hành.',
  items:[
   {title:'Linh Thú đang đồng hành',text:'Kiểm tra Linh Thú đang trang bị và các bonus/hỗ trợ đang nhận.',selector:'#petActive'},
   {title:'Sức chứa',text:'Theo dõi giới hạn kho trứng và số Linh Thú đang sở hữu.',selector:'#petCapacity'},
   {title:'Kho Trứng',text:'Chọn trứng để bắt đầu ấp. Trứng có phẩm cấp khác nhau và thời gian nở riêng.',selector:'#petEggs'},
   {title:'Linh Thú đã nở',text:'Xem danh sách Linh Thú, trang bị/tháo, cho ăn và kiểm tra chỉ số.',selector:'#petList'},
   {title:'Độ no',text:'Độ no giảm theo thời gian. Hãy cho ăn để tránh Linh Thú rời đi khi độ no về 0.',selector:'#petList, #petActive'}
  ]
 },
 {
  key:'history', icon:'/static/assets/menu/lich-su.webp', title:'Lịch Sử', page:'history',
  text:'Tra cứu nhanh 5 bản ghi gần nhất của từng loại hoạt động; dữ liệu cũ vẫn được lưu trong hệ thống.',
  items:[
   {title:'Lịch Luyện',text:'Hiển thị tối đa 5 trận gần nhất với kết quả, EXP và phần thưởng.',selector:'#page-history button[onclick*="battle"]'},
   {title:'Đột Kích',text:'Hiển thị 5 lần đột kích gần nhất và thay đổi tài nguyên liên quan.',selector:'#page-history button[onclick*="raid"]'},
   {title:'Bế Quan',text:'Hiển thị 5 lần Bế Quan/Xuất Quan gần nhất, EXP nhận/trừ và lý do kết thúc.',selector:'#page-history button[onclick*="retreat"]'},
   {title:'Đối Chiến',text:'Hiển thị 5 kết quả PvP gần nhất.',selector:'#page-history button[onclick*="pvp"]'},
   {title:'Luyện Đan / Luyện Khí',text:'Hiển thị 5 lần chế tạo gần nhất: thành công/thất bại, thành phẩm, phẩm và độ tinh khiết.',selector:'#page-history button[onclick*="craft"]'},
   {title:'Sản Vật',text:'Hiển thị 5 lượt thu thập gần nhất.',selector:'#page-history button[onclick*="resource"]'}
  ]
 },

 {
  key:'inventory', icon:'/static/assets/menu/nhan-khong-gian.webp', title:'Giới Chỉ', page:'inventory',
  text:'Kho vật phẩm đã được chia tab và ẩn chi tiết để giảm rối giao diện.',
  items:[
   {title:'6 tab vật phẩm',text:'Giới Chỉ chia thành Đan, Trang bị, Dược liệu, Khoáng vật, Tiền và Khác. Mỗi tab có số lượng riêng.',selector:'#inventoryTabs, .inventory-tabs, #page-inventory .social-tabs'},
   {title:'Thẻ vật phẩm gọn',text:'Khi chưa bấm, thẻ chỉ hiện icon, tên, phẩm/trạng thái cơ bản và số lượng; không còn đổ toàn bộ tác dụng ra danh sách.',selector:'#inventoryList, #inventoryGrid, #page-inventory article'},
   {title:'Bấm để xem chi tiết',text:'Bấm vào vật phẩm để mở popup. Tại đây mới xem mô tả, tác dụng thực tế, option, điều kiện dùng và các nút thao tác.',selector:'#page-inventory .inventory-item, #page-inventory article'},
   {title:'Đan / Đan Phương',text:'Đan Dược hiển thị tác dụng thực tế khi mở chi tiết. Đan Phương cho biết thành phẩm/công dụng; công thức đầy đủ được quản lý trong Luyện Đan khi đã học.',selector:'#page-inventory .inventory-item, #page-inventory article'},
   {title:'Trang bị',text:'Chỉ vật phẩm trang bị mới có thao tác Trang bị. Dược liệu, khoáng vật và tiền không còn hiện nút Trang bị sai loại.',selector:'#page-inventory .inventory-item, #page-inventory article'},
   {title:'Tiền và vật phẩm đặc biệt',text:'Tiền nằm ở tab riêng và không thể bị vứt nhầm từ popup. Sách, trứng, đồ Động Phủ và loại đặc biệt được gom trong Khác nếu không thuộc 5 nhóm chính.',selector:'#page-inventory .inventory-item, #page-inventory article'}
  ]
 },

 {
  key:'city', icon:'/static/assets/menu/vao-thanh.webp', title:'Vào Thành', page:'city',
  text:'Trung tâm NPC và cửa hàng, chỉ hiện khi bạn ở khu vực an toàn.',
  items:[
   {title:'Tàng Kinh Các',text:'Mua/bán Công Pháp và sử dụng các chức năng liên quan đến kỹ năng/công pháp.',selector:'#page-city .city-location, #cityLocations, #page-city article'},
   {title:'Đan Các',text:'Mua Đan Phương, Đan Dược và Trận Pháp Đan Đạo. Đan Phương trong shop có thể xem tác dụng thành phẩm.',selector:'#page-city .city-location, #cityLocations, #page-city article'},
   {title:'Luyện Khí Các',text:'Mua Pháp Bảo, bản vẽ, Lò Luyện Khí, Trận Pháp Khí Đạo và các dịch vụ Luyện Khí.',selector:'#page-city .city-location, #cityLocations, #page-city article'},
   {title:'Trân Bảo Các',text:'Mua trang bị, Lò Đan, thảo dược, khoáng vật và các kỳ trân khác.',selector:'#page-city .city-location, #cityLocations, #page-city article'},
   {title:'Mua vật phẩm',text:'Kiểm tra loại tiền, giá, phẩm cấp và độ tinh khiết trước khi xác nhận mua.',selector:'#page-city .shop-item, #page-city button, #page-city article'},
   {title:'Bán vật phẩm',text:'Một số NPC cho phép bán vật phẩm. Hãy kiểm tra giá bán trước khi xác nhận.',selector:'#page-city button, #page-city article'}
  ]
 },
 {
  key:'rank', icon:'/static/assets/menu/bxh.webp', title:'BXH', page:'rank',
  text:'Thiên Bảng xếp hạng thành tích toàn server.',
  items:[
   {title:'BXH Tu Vi',text:'Xếp hạng người chơi theo tiến độ tu luyện/cảnh giới.',selector:'#rankTabTuVi'},
   {title:'BXH Bí Cảnh',text:'Xếp theo tầng Bí Cảnh cao nhất; chỉ người đạt từ tầng 2 trở lên mới hiển thị.',selector:'#rankTabBiCanh'},
   {title:'BXH Tiền Tài',text:'Quy đổi các loại tiền tệ về giá trị Linh Thạch rồi xếp hạng tổng tài sản.',selector:'#rankTabTienTai'},
   {title:'BXH Tông Môn',text:'Xếp hạng Tông Môn theo EXP Tông Môn.',selector:'#rankTabTongMon'},
   {title:'Danh sách xếp hạng',text:'Chuyển tab để xem thứ hạng, tên và giá trị tương ứng của từng bảng.',selector:'#rankList, #page-rank .rank-list'}
  ]
 },
 {
  key:'dungeon', icon:'/static/assets/menu/bi-canh.webp', title:'Bí Cảnh', page:'dungeon',
  text:'Thử thách nhiều tầng, đồng thời là nơi rèn Kỹ Năng và thử nghiệm build/Combo.',
  items:[
   {title:'Tiến vào Bí Cảnh',text:'Bắt đầu lượt mới. Khi đang trong Bí Cảnh, một số chức năng bên ngoài bị khóa.',selector:'#dungeonStartBtn'},
   {title:'Trạng thái tầng',text:'Theo dõi tầng, HP, quái và phần thưởng tích lũy.',selector:'#dungeonState, #page-dungeon .mode-info, #page-dungeon article'},
   {title:'Kỹ Năng trong Bí Cảnh',text:'Dùng các kỹ năng Chủ Động đã trang bị; cooldown, Nội năng, hiệu ứng và combo đều hoạt động giống hệ combat chính.',selector:'#page-dungeon button, #dungeonCombat, #page-dungeon article'},
   {title:'EXP / Thuần Thục',text:'Sử dụng kỹ năng trong Bí Cảnh cũng tăng tiến độ Kỹ Năng và Công Pháp, nên đây là nơi tốt để thử build.',selector:'#page-dungeon button, #dungeonCombat'},
   {title:'Truyền Thừa / Buff',text:'Ở các mốc phù hợp chọn buff hỗ trợ để tạo hướng build tạm thời cho lượt Bí Cảnh hiện tại.',selector:'#dungeonBuffs, #page-dungeon .dungeon-buff, #page-dungeon article'},
   {title:'Rời Bí Cảnh',text:'Có thể chủ động rời; tầng cao nhất vẫn dùng cho BXH Bí Cảnh.',selector:'#page-dungeon button[onclick*="leave"], #page-dungeon article'}
  ]
 },

 {
  key:'sect', icon:'/static/assets/menu/tong-mon.webp', title:'Tông Môn', page:'sect',
  text:'Tìm, gia nhập và phát triển Tông Môn.',
  items:[
   {title:'Tìm Tông Môn',text:'Tìm theo tên Tông Môn hoặc Tông chủ rồi gửi yêu cầu gia nhập nếu đủ điều kiện.',selector:'#page-sect .sect-rank-btn'},
   {title:'Thông tin Tông Môn',text:'Khi đã có Tông Môn, xem cấp, EXP, thành viên và các quyền lợi hiện tại.',selector:'#sectInfo'},
   {title:'Đóng góp',text:'Đóng góp tiền/vật phẩm để tăng EXP Tông Môn và nhận điểm đóng góp theo cấu hình.',selector:'#page-sect button[onclick*="donate"]'},
   {title:'Tông Môn Bảo Các',text:'Đóng góp, niêm yết hoặc mua vật phẩm trong kho/bảo các của Tông Môn.',selector:'#page-sect button[onclick*="treasure"]'},
   {title:'Trận Pháp Tông Môn',text:'Kích hoạt hoặc duy trì Trận Pháp để nhận hiệu ứng tập thể.',selector:'#page-sect button[onclick*="formation"]'},
   {title:'Chat Tông Môn',text:'Trò chuyện riêng với thành viên trong cùng Tông Môn.',selector:'#page-sect button[onclick*="chat"]'},
   {title:'Thành viên',text:'Danh sách thành viên chỉ hiển thị khi bạn đã có Tông Môn. Chức vụ quyết định quyền quản lý.',selector:'#sectMembersSection, #sectMembers'}
  ]
 },
 {
  key:'social', icon:'/static/assets/menu/quan-he.webp', title:'Quan Hệ', page:'social',
  text:'Quản lý bạn bè, đạo lữ, kẻ thù, tin nhắn và giao dịch.',
  items:[
   {title:'Đạo Hữu',text:'Xem danh sách bạn bè/Đạo Hữu và các tương tác liên quan.',selector:'#page-social button[onclick*="loadSocial(0)"]'},
   {title:'Đạo Lữ',text:'Xem và quản lý quan hệ Đạo Lữ nếu hệ thống cho phép.',selector:'#page-social button[onclick*="loadSocial(1)"]'},
   {title:'Kẻ Thù',text:'Theo dõi người chơi đã đánh dấu là Kẻ Thù.',selector:'#page-social button[onclick*="loadSocial(2)"]'},
   {title:'Tin nhắn riêng',text:'Mở danh sách hội thoại và gửi tin trực tiếp cho người chơi khác.',selector:'#page-social button[onclick*="openPrivateChat"]'},
   {title:'Giao dịch',text:'Tạo hoặc xử lý đề nghị giao dịch. Kiểm tra vật phẩm, số lượng và giá trước khi chấp nhận.',selector:'#page-social button[onclick*="openTradeCenter"]'},
   {title:'Tìm người chơi',text:'Nhập tên để tìm người chơi và thực hiện các hành động xã giao phù hợp.',selector:'#page-social button[onclick*="searchSocial"]'}
  ]
 }
];

let __functionGuide = null;
let __functionGuideStep = 0;

function functionGuideSteps(g) {
    const steps=[
      {
        selector:g.entrySelector || `.nav[data-page="${g.page}"]`,
        title:g.title,
        text:g.entryText || `Nhấn ${g.title} để mở menu này.`,
        page:g.entrySelector ? g.page : null,
        menuImage:g.icon
      }
    ];
    for(const item of (g.items||[])){
        steps.push({
            selector:item.selector || null,
            title:item.title,
            text:item.text,
            page:g.page,
            menuImage:g.icon,
            prepare:item.prepare || null,
            openFirst:item.openFirst || null
        });
    }
    return steps;
}

function stopFunctionGuide(){
    const endedGuide=__functionGuide;
    __functionGuide=null;
    __functionGuideStep=0;
    if(__tutorialMode==='function'){ __tutorialRunning=false; __tutorialMode=null; }
    tutorialClearTarget();
    const root=$('newbieTutorial'); if(root) root.classList.add('hidden');
    if(endedGuide?.key==='cultivate'){
        try{ closeSkillLoadout(); }catch(e){}
        try{ closeCongPhap(); }catch(e){}
    }
}

function runFunctionGuide(key){
    const g=FUNCTION_GUIDES.find(x=>x.key===key);
    if(!g) return;
    closeNewbieGuide();
    if(__storyTutorialRunning) storyTutorialStop(false);
    if(__tutorialMode==='basic'){
        tutorialClearTarget();
        __tutorialRunning=false;
    }
    tutorialClearTarget();
    __functionGuide=g;
    __functionGuideStep=0;
    __tutorialRunning=true;
    __tutorialMode='function';
    renderFunctionGuideStep();
}


function functionGuideTargetForStep(g, stepIndex, step){
    if(stepIndex===0){
        return findVisibleSelector(step?.selector || g.entrySelector || `.nav[data-page="${g.page}"]`);
    }

    if(step?.selector){
        const exact=findVisibleSelector(step.selector);
        if(exact){
            const r=exact.getBoundingClientRect();
            if(r.width>0 && r.height>0){
                // Không spotlight nguyên một panel/article lớn: lớp tối sẽ che gần hết màn hình
                // và hộp hướng dẫn dễ bị đẩy sai vị trí. Ưu tiên một mục nhỏ bên trong.
                const tooLarge = r.height > Math.min(190, window.innerHeight * 0.28)
                    || (r.width > window.innerWidth * 0.72 && r.height > 130);
                if(tooLarge){
                    const innerSelectors=[
                        '.section-title',
                        '.khoi-dao-head',
                        '.mode-info',
                        '.actions button:not([disabled]):not(.hidden)',
                        'button:not([disabled]):not(.hidden)',
                        'h2','h3'
                    ];
                    for(const sel of innerSelectors){
                        const child=exact.matches?.(sel) ? exact : exact.querySelector?.(sel);
                        if(child && child.offsetParent!==null){
                            const cr=child.getBoundingClientRect();
                            if(cr.width>0 && cr.height>0 && cr.height<150 && cr.width<window.innerWidth*0.94){
                                return child;
                            }
                        }
                    }
                }
                if(r.height<320 && r.width<window.innerWidth*0.96){
                    return exact;
                }
            }
        }
    }

    // Nếu mục chi tiết chưa tồn tại ở kỹ năng đầu tiên, giữ spotlight trong modal
    // thay vì nhảy ra phần tử phía sau modal.
    if(step?.prepare==='skill'){
        return findVisibleSelector('#skillLoadoutModal .v68-skill-accordion, #skillLoadoutModal .v68-skill-tabs, #skillLoadoutModal .alchemy-popup');
    }
    if(step?.prepare==='congphap'){
        return findVisibleSelector('#congPhapModal .v68-manual, #congPhapModal #congPhapContent, #congPhapModal .alchemy-popup');
    }

    const page=document.querySelector(`#page-${g.page}`);
    if(page){
        const candidates=['.section-title','.mode-info','h2','h3','button:not([disabled]):not(.hidden)'];
        for(const sel of candidates){
            const el=page.querySelector(sel);
            if(el && el.offsetParent!==null){
                const r=el.getBoundingClientRect();
                if(r.width>0 && r.height>0 && r.height<220 && r.width<window.innerWidth*0.92){
                    return el;
                }
            }
        }
    }
    return findVisibleSelector(`.nav[data-page="${g.page}"]`);
}

async function functionGuidePrepareStep(step){
    if(!step) return;
    try{
        if(step.prepare==='skill'){
            closeCongPhap?.();
            await openSkillLoadout();
            if(step.openFirst==='skill'){
                const first=document.querySelector('#skillLoadoutGrid .v68-skill-accordion');
                if(first && !first.open){ first.open=true; }
            }
        } else if(step.prepare==='congphap'){
            closeSkillLoadout?.();
            await openCongPhap(__congPhapHe || 'hoa');
            if(step.openFirst==='congphap'){
                const first=document.querySelector('#congPhapContent .v68-manual');
                if(first && !first.open){ first.open=true; }
            }
        }
    }catch(e){ console.warn('[GUIDE] prepare step failed', e); }
}

async function renderFunctionGuideStep(){
    if(!__functionGuide || !__tutorialRunning || __tutorialMode!=='function') return;
    const steps=functionGuideSteps(__functionGuide);
    const s=steps[__functionGuideStep];
    if(!s){ stopFunctionGuide(); toast(`✅ Đã xem hướng dẫn ${__functionGuide.title}`); return; }

    tutorialClearTarget();
    if(s.page) openPage(s.page);
    await functionGuidePrepareStep(s);

    setTimeout(()=>{
      if(!__functionGuide || !__tutorialRunning) return;
      let target=functionGuideTargetForStep(__functionGuide,__functionGuideStep,s);
      if(!target){ setTimeout(renderFunctionGuideStep,300); return; }
      __tutorialSelector=null;

      __tutorialTarget=target;
      target.classList.add('tutorial-target-active');

      // Đưa mục tiêu vào vùng giữa nhìn thấy được nhưng chừa chỗ cho hộp hướng dẫn.
      const r0=target.getBoundingClientRect();
      if(r0.top<90 || r0.bottom>window.innerHeight*0.68){
          target.scrollIntoView({behavior:'smooth',block:'center',inline:'nearest'});
      }

      const root=$('newbieTutorial'); if(root) root.classList.remove('hidden');
      const titleEl=$('tutorialTitle');
      if(titleEl){
        titleEl.innerHTML=`<span class="tutorial-title-with-menu"><img src="${s.menuImage||__functionGuide.icon}" alt=""><span>${esc(s.title)}</span></span>`;
      }
      $('tutorialText').textContent=s.text;
      $('tutorialProgress').textContent=`${__functionGuideStep+1}/${steps.length}`;
      $('tutorialProgress')?.parentElement?.querySelector('.basic-tutorial-nav')?.classList.add('hidden');
      $('tutorialProgress')?.parentElement?.querySelector('.story-tutorial-nav')?.classList.add('hidden');

      const actions=$('tutorialProgress')?.parentElement;
      if(actions){
        let nav=actions.querySelector('.function-guide-nav');
        if(!nav){
          nav=document.createElement('span');
          nav.className='function-guide-nav';
          nav.innerHTML='<button class="ghost small" onclick="functionGuidePrev()">←</button><button class="gold small" onclick="functionGuideNext()">Tiếp →</button>';
          actions.insertBefore(nav,actions.lastElementChild);
        }
        nav.classList.remove('hidden');
      }
      setTimeout(tutorialPosition,260);
    },180);
}

function functionGuideNext(){
    if(!__functionGuide) return;
    __functionGuideStep++;
    renderFunctionGuideStep();
}
function functionGuidePrev(){
    if(!__functionGuide) return;
    __functionGuideStep=Math.max(0,__functionGuideStep-1);
    renderFunctionGuideStep();
}

function openNewbieGuide(){
    const modal=$('newbieGuideModal'), list=$('newbieGuideList');
    if(!modal||!list){
        console.error('[TUTORIAL] Không tìm thấy modal hướng dẫn');
        toast('Không thể mở Hướng dẫn tân thủ. Hãy tải lại trang.', true);
        return;
    }

    const seen=tutorialGet('seen',[]);
    const basicCount=BASIC_GUIDE_REPLAY.filter(x=>seen.includes(x[0])).length;
    const storyCount=STORY_TUTORIAL.filter(x=>seen.includes(x.id)).length;

    list.innerHTML=`
      <section class="guide-overview-card">
        <div>
          <b>🌱 Hướng dẫn nhập môn</b>
          <div class="muted">Đã xem ${basicCount}/${BASIC_GUIDE_REPLAY.length} bước cơ bản.</div>
        </div>
        <button class="gold" onclick="closeNewbieGuide(); tutorialClearTarget(); tutorialSet('state','new'); __tutorialStep=0; __tutorialRunning=false; __tutorialMode=null; __storyTutorialRunning=false; setTimeout(startNewbieTutorial,120)">▶ Xem lại</button>
      </section>

      <section class="guide-overview-card">
        <div>
          <b>📜 Nhiệm vụ cốt truyện</b>
          <div class="muted">Đã xem ${storyCount}/${STORY_TUTORIAL.length} bước. Hướng dẫn đã cập nhật Linh Căn, Thể Chất, Kỹ Năng, Công Pháp, Luyện Đan và Hành Trình Khởi Đạo.</div>
        </div>
        <button class="gold" onclick="closeNewbieGuide(); startStoryTutorial(true)">▶ Bắt đầu</button>
      </section>

      <section class="guide-overview-card">
        <div>
          <b>🌱 Hành Trình Khởi Đạo · 20 phút đầu</b>
          <div class="muted">6 mốc đầu game nằm ngay trong Động Phủ: thức tỉnh căn cốt, tu luyện, Lịch Luyện, trang bị/dùng Kỹ Năng, Vào Thành và hoàn thiện vòng chiến đấu đầu tiên.</div>
        </div>
        <button class="blue" onclick="closeNewbieGuide(); openPage('cultivate'); setTimeout(()=>document.getElementById('khoiDaoSummary')?.scrollIntoView({behavior:'smooth',block:'center'}),180)">▶ Xem mốc</button>
      </section>


      <h3 class="guide-function-title">Hướng dẫn chi tiết từng menu</h3>
      <div class="guide-function-grid">
        ${FUNCTION_GUIDES.map(g=>`
          <article class="guide-function-card">
            <div class="guide-function-head">
              <img src="${g.icon}" class="guide-menu-image" alt="${esc(g.title)}">
              <div><b>${esc(g.title)}</b><small>${(g.items||[]).length} mục hướng dẫn</small></div>
            </div>
            <p>${esc(g.text)}</p>
            <details class="guide-detail-list">
              <summary>📚 Xem hướng dẫn chi tiết từng mục</summary>
              <div class="guide-detail-items">
                ${(g.items||[]).map((x,i)=>`
                  <div class="guide-detail-item">
                    <b>${i+1}. ${esc(x.title)}</b>
                    <span>${esc(x.text)}</span>
                  </div>`).join('')}
              </div>
            </details>
            <button class="ghost guide-direct-btn" onclick="runFunctionGuide('${g.key}')">
              ☝️ Chỉ dẫn trực tiếp từng mục
            </button>
          </article>`).join('')}
      </div>`;

    modal.classList.remove('hidden');
    document.body.classList.add('modal-open');
}

function closeNewbieGuide(){
    const modal=$('newbieGuideModal');
    if(!modal) return;
    modal.classList.add('hidden');
    document.body.classList.remove('modal-open');
}
window.openNewbieGuide=openNewbieGuide;
window.closeNewbieGuide=closeNewbieGuide;
window.runFunctionGuide=runFunctionGuide;
window.functionGuideNext=functionGuideNext;
window.functionGuidePrev=functionGuidePrev;
window.basicTutorialNext=basicTutorialNext;
window.basicTutorialPrev=basicTutorialPrev;
window.goKhoiDao=goKhoiDao;

// Sau tutorial cơ bản lần đầu, tự gợi ý tutorial cốt truyện.
// Không tự chạy lại nếu nhân vật này đã xem.
const __oldTutorialFinish=tutorialFinish;
tutorialFinish=function(skipped=false){
    __oldTutorialFinish(skipped);
    if(!skipped && !tutorialGet('story_prompted',false)){
        tutorialSet('story_prompted',true);
        setTimeout(async()=>{ if(await ttConfirm({title:'Hướng dẫn Cốt Truyện', message:'Bạn có muốn xem hướng dẫn chi tiết Nhiệm Vụ Cốt Truyện không?', confirmText:'Xem hướng dẫn', cancelText:'Để sau'})) startStoryTutorial(true); },450);
    }
};


document.addEventListener('DOMContentLoaded',()=>{
  const b=document.getElementById('newbieGuideBtn');
  if(b && !b.dataset.guideBound){
    b.dataset.guideBound='1';
    b.addEventListener('click',(e)=>{
      e.preventDefault();
      openNewbieGuide();
    });
  }
});


// ===== V70 · Thiên Mệnh / Kỳ Ngộ =====
let __kyNgoData = null;
let __kyNgoAutoShownId = 0;
let __kyNgoLastResult = null;

function kyNgoEsc(v){
    return typeof socialEsc === 'function' ? socialEsc(String(v ?? '')) : String(v ?? '').replace(/[&<>"']/g, s=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));
}
function kyNgoSourceName(src){
    return ({tu_luyen:'Tu Luyện',be_quan:'Bế Quan',lich_luyen:'Lịch Luyện',bi_canh:'Bí Cảnh',di_chuyen:'Di chuyển',dot_pha:'Phá Cảnh',chuoi:'Chuỗi Kỳ Ngộ',test:'Thiên Cơ'})[String(src||'')] || 'Thiên Cơ';
}
function kyNgoTypeName(v){
    return ({nhan_qua:'Nhân Quả',truyen_thua:'Truyền Thừa',tai_nguyen:'Tài Nguyên',linh_can:'Linh Căn',chuoi:'Chuỗi Kỳ Ngộ',ma_dao:'Ma Đạo',dia_vuc:'Địa Vực',be_quan:'Bế Quan',thien_menh:'Thiên Mệnh',dot_pha:'Phá Cảnh',bi_canh:'Bí Cảnh'})[String(v||'')] || 'Kỳ Ngộ';
}
function kyNgoTime(ts){
    const n=Number(ts||0); if(!n)return '—';
    try{return new Date(n*1000).toLocaleString('vi-VN',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'})}catch{return '—'}
}
function renderKyNgoStats(elId, stats){
    const el=$(elId); if(!el)return; const s=stats||{};
    el.innerHTML=`<div><small>🧿 Cơ Duyên</small><b>${Number(s.co_duyen||0).toLocaleString('vi-VN')}</b></div><div><small>✨ Khí Vận</small><b>${Number(s.khi_van||0).toLocaleString('vi-VN')}</b></div><div><small>☯ Nghiệp Lực</small><b>${Number(s.nghiep_luc||0).toLocaleString('vi-VN')}</b></div>`;
}
function kyNgoCostHint(cost){
    const c=cost||{}, rows=[];
    if(Number(c.linh_thach||0)>0)rows.push(`${Number(c.linh_thach).toLocaleString('vi-VN')} Linh Thạch`);
    if(Number(c.co_duyen||0)>0)rows.push(`${Number(c.co_duyen)} Cơ Duyên`);
    for(const x of (c.items||[]))rows.push(`${Number(x.qty||1)} ${x.ten||('vật phẩm #'+Number(x.id||0))}`);
    return rows.length?`Chi phí: ${rows.join(' · ')}`:'';
}
function renderKyNgoPending(pending){
    const box=$('kyNgoPendingBox'); if(!box)return;
    if(!pending){box.innerHTML='<div class="ky-ngo-empty">Hiện không có Kỳ Ngộ đang chờ. Hãy tiếp tục tu hành, khám phá và chiến đấu.</div>';return;}
    const choices=(pending.choices||[]).map(c=>{
        const req=(c.requirements||[]).join(' · '), cost=kyNgoCostHint(c.cost);
        const sub=[c.mo_ta,cost].filter(Boolean).map(kyNgoEsc).join(' · ');
        return `<button class="ky-ngo-choice" ${c.available?'':'disabled'} onclick="chooseKyNgo(${Number(c.id)})"><b>${kyNgoEsc(c.ten)}</b>${sub?`<small>${sub}</small>`:''}${req?`<small class="req">🔒 ${kyNgoEsc(req)}</small>`:''}</button>`;
    }).join('');
    box.innerHTML=`<div class="ky-ngo-event"><div class="ky-ngo-event-head"><h3>${kyNgoEsc(pending.ten)}</h3><span>${kyNgoEsc(kyNgoTypeName(pending.loai))} · ${kyNgoEsc(kyNgoSourceName(pending.nguon))}</span></div><p>${kyNgoEsc(pending.mo_ta)}</p><div class="ky-ngo-choice-list">${choices||'<span class="muted">Chưa có lựa chọn.</span>'}</div></div>`;
}
function renderKyNgoHistory(rows){
    const box=$('kyNgoHistory'); if(!box)return;
    if(!(rows||[]).length){box.innerHTML='<div class="ky-ngo-empty">Nhật ký còn trống.</div>';return;}
    box.innerHTML=rows.map(x=>{
        const k=x.ket_qua||{}, gains=(k.reward||[]).join(' · '), costs=(k.cost||[]).join(' · ');
        return `<div class="ky-ngo-history-item"><div class="top"><b>${kyNgoEsc(x.ten)}</b><small>${kyNgoTime(x.resolved_at||x.triggered_at)} · ${kyNgoEsc(kyNgoSourceName(x.nguon))}</small></div><p>${kyNgoEsc(k.text||'Kỳ ngộ đã kết thúc.')}</p>${gains?`<div class="gain">${kyNgoEsc(gains)}</div>`:''}${costs?`<div class="muted">${kyNgoEsc(costs)}</div>`:''}</div>`;
    }).join('');
}
function renderKyNgoStatus(data){
    __kyNgoData=data||{}; const stats=__kyNgoData.stats||{};
    renderKyNgoStats('kyNgoDestinyStats',stats); renderKyNgoStats('kyNgoModalStats',stats);
    const hint=$('kyNgoPendingHint');
    if(hint){
        if(__kyNgoData.pending){hint.classList.add('pending');hint.innerHTML=`🪷 <b>${kyNgoEsc(__kyNgoData.pending.ten)}</b> đang chờ bạn lựa chọn.`}
        else{hint.classList.remove('pending');hint.textContent=`Đã gặp ${Number(__kyNgoData.discovered||0)}/${Number(__kyNgoData.total||0)} loại Kỳ Ngộ · tiếp tục tu hành để gặp thiên cơ mới.`}
    }
    renderKyNgoPending(__kyNgoData.pending); renderKyNgoHistory(__kyNgoData.history||[]);
    if($('kyNgoDiscoverCount'))$('kyNgoDiscoverCount').textContent=`Đã gặp ${Number(__kyNgoData.discovered||0)}/${Number(__kyNgoData.total||0)} loại`;
}
async function loadKyNgoStatus(autoOpen=false){
    if(!token)return null;
    try{
        const d=await api('/api/ky-ngo'); renderKyNgoStatus(d);
        if(autoOpen&&d.pending&&Number(d.pending.id)!==Number(__kyNgoAutoShownId||0)){
            __kyNgoAutoShownId=Number(d.pending.id); openKyNgoCenter(false);
        }
        return d;
    }catch(e){return null}
}
function handleKyNgoPayload(pending){
    if(!pending)return;
    const resultBox=$('kyNgoResultBox');
    if(resultBox){resultBox.classList.add('hidden');resultBox.innerHTML=''}
    __kyNgoLastResult=null;
    if(!__kyNgoData)__kyNgoData={stats:{co_duyen:player?.co_duyen||0,khi_van:player?.khi_van||0,nghiep_luc:player?.nghiep_luc||0},history:[],discovered:0,total:0};
    __kyNgoData.pending=pending; renderKyNgoStatus(__kyNgoData);
    if(Number(pending.id)!==Number(__kyNgoAutoShownId||0)){
        __kyNgoAutoShownId=Number(pending.id); openKyNgoCenter(false);
    }
}
async function openKyNgoCenter(reload=true){
    $('kyNgoModal')?.classList.remove('hidden'); document.body.classList.add('ky-ngo-open');
    if(reload)await loadKyNgoStatus(false);
}
function closeKyNgoCenter(){const m=$('kyNgoModal'),b=$('kyNgoResultBox');m?.classList.add('hidden');document.body.classList.remove('ky-ngo-open');if(b){b.classList.add('hidden');b.innerHTML=''}__kyNgoLastResult=null}
async function chooseKyNgo(choiceId){
    try{
        const r=await api('/api/ky-ngo/choose/'+Number(choiceId),{method:'POST'});
        if(r.player){player=r.player;renderPlayer()}
        __kyNgoLastResult=r.result||null;
        const box=$('kyNgoResultBox');
        if(box&&r.result){
            const k=r.result, tags=[...(k.cost||[]),...(k.reward||[])];
            box.classList.remove('hidden');
            box.innerHTML=`<h3>✨ ${kyNgoEsc(r.event?.ten||'Kỳ Ngộ')}</h3><p>${kyNgoEsc(k.text||'')}</p>${tags.length?`<div class="ky-ngo-result-tags">${tags.map(x=>`<span>${kyNgoEsc(x)}</span>`).join('')}</div>`:''}${k.next?`<div class="ky-ngo-chain-note">🔗 Nhân quả chưa dứt: <b>${kyNgoEsc(k.next.ten)}</b> có thể xuất hiện về sau.</div>`:''}`;
        }
        renderKyNgoStatus(r.status||{}); toast('Kỳ Ngộ đã kết thúc.');
        loadInventory().catch(()=>{});
    }catch(e){toast(e.message,true)}
}

setInterval(()=>{
    if(!document.hidden && token && !$('game')?.classList.contains('hidden')) loadKyNgoStatus(true).catch(()=>{});
},60000);


// ===== V71: Đạo Tâm · Tâm Ma · Thiên Kiếp =====
let __daoTamState = null;
function dtEsc(v){return String(v??'').replace(/[&<>"]/g,s=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[s]))}
function fmtNum(v){return Number(v||0).toLocaleString('vi-VN')}
function daoPreviewRows(preview, isTrib){
    if(!preview) return '<p class="muted">Chưa có dữ liệu.</p>';
    const m=preview.modifiers||{};
    const readyNote=preview.ready===false
        ? `<div class="mode-info danger"><b>Chưa sẵn sàng:</b> ${dtEsc((preview.not_ready_reasons||[]).join(' '))}</div>`
        : `<div class="mode-info success"><b>Đã đủ điều kiện.</b> ${isTrib?'Vượt hết đạo lôi sẽ hoàn tất Độ Kiếp.':'Tỷ lệ hiển thị chính là tỷ lệ server sử dụng.'}</div>`;
    if(isTrib){
        return `${readyNote}
            <div class="row"><span>Mục tiêu</span><b>${dtEsc(preview.target||'')}</b></div>
            <div class="row"><span>Số đạo lôi</span><b>${fmtNum(preview.waves||0)}</b></div>
            <div class="row"><span>Độ khó</span><b>${fmtNum(preview.difficulty_percent||0)}%</b></div>
            <div class="row"><span>Sát thương nền</span><b>${fmtNum(preview.base_damage_percent||0)}%</b></div>
            <div class="row"><span>Đạo Tâm</span><b>+${fmtNum(m.dao_tam_percent||0)}%</b></div>
            <div class="row"><span>Khí Vận</span><b>+${fmtNum(m.khi_van_percent||0)}%</b></div>
            <div class="row"><span>Thể Chất</span><b>${Number(m.the_chat_percent||0)>=0?'+':''}${fmtNum(m.the_chat_percent||0)}%</b></div>
            <div class="row"><span>Nghiệp Lực</span><b>-${fmtNum(m.nghiep_luc_penalty_percent||0)}%</b></div>
            <div class="row"><span>Thần Hồn</span><b>+${fmtNum(m.than_hon_percent||0)}%</b></div>
            <div class="row"><span>Chỉ số phòng hộ thực</span><b>-${fmtNum(m.combat_guard_percent||0)}% độ khó</b></div>`;
    }
    return `${readyNote}
        <div class="row"><span>Mục tiêu</span><b>${dtEsc(preview.target||'')}</b></div>
        <div class="row"><span>Tỷ lệ nền</span><b>${fmtNum(preview.base_success_percent||0)}%</b></div>
        <div class="row"><span>Tỷ lệ cuối</span><b>${fmtNum(preview.final_success_percent||0)}%</b></div>
        <div class="row"><span>Nguy cơ Tâm Ma</span><b>${fmtNum(preview.tam_ma_risk_percent||0)}%</b></div>
        <div class="row"><span>Đạo Tâm</span><b>+${fmtNum(m.dao_tam_percent||0)}%</b></div>
        <div class="row"><span>Cơ Duyên</span><b>+${fmtNum(m.co_duyen_percent||0)}%</b></div>
        <div class="row"><span>Khí Vận</span><b>+${fmtNum(m.khi_van_percent||0)}%</b></div>
        <div class="row"><span>May mắn chiến đấu</span><b>+${fmtNum(m.may_man_chien_dau_percent||0)}%</b></div>
        <div class="row"><span>Thể Chất</span><b>${Number(m.the_chat_percent||0)>=0?'+':''}${fmtNum(m.the_chat_percent||0)}%</b></div>
        <div class="row"><span>Công Pháp</span><b>+${fmtNum(m.cong_phap_percent||0)}%</b></div>
        <div class="row"><span>Phá Cảnh Đan</span><b>+${fmtNum(m.dan_pha_canh_percent||0)}%</b></div>
        <div class="row"><span>Nghiệp Lực</span><b>-${fmtNum(m.nghiep_luc_penalty_percent||0)}%</b></div>
        <div class="row"><span>Thần Hồn</span><b>+${fmtNum(m.than_hon_percent||0)}% · giảm Tâm Ma ${fmtNum(m.giam_tam_ma_percent||0)}%</b></div>`;
}
function renderTamMaPanel(data){
    const box=$('tamMaPanel'); if(!box) return;
    const p=data?.pending_tam_ma;
    if(!p){ box.classList.add('hidden'); box.innerHTML=''; return; }
    const pct=Math.max(0,Math.min(100, Number(p.hp||0)/Math.max(1,Number(p.hp_max||1))*100));
    const actions=(p.actions||[]).map(a=>`<button class="dao-action-btn" onclick="actTamMa('${a.key}')"><b>${dtEsc(a.ten)}</b><small>${dtEsc(a.mo_ta)}</small></button>`).join('');
    const logs=(p.logs||[]).slice().reverse().map(x=>`<div class="dao-log-item">${dtEsc(x)}</div>`).join('') || '<div class="muted">Chưa có giao phong.</div>';
    box.classList.remove('hidden');
    box.innerHTML=`<div class="dao-trial-title"><b>🩸 Tâm Ma: ${dtEsc(p.target_name||'')}</b><span>Ổn định ${fmtNum(p.stability||0)}% · Lượt ${fmtNum(p.turn||0)}/${fmtNum(p.max_turn||3)}</span></div>
    <div class="dao-progress"><i style="width:${pct}%"></i></div>
    <div class="dao-pill-line"><span class="dao-pill">Sinh lực Tâm Ma: ${fmtNum(p.hp||0)}/${fmtNum(p.hp_max||1)}</span><span class="dao-pill">Chỉ hiện mini-game khi nguy cơ Tâm Ma thực sự xảy ra</span></div>
    <div class="dao-action-list">${actions}</div><div class="dao-log-list">${logs}</div>`;
}
function renderThienKiepPanel(data){
    const box=$('thienKiepPanel'); if(!box) return;
    const p=data?.pending_thien_kiep;
    if(!p){ box.classList.add('hidden'); box.innerHTML=''; return; }
    const pct=Math.max(0,Math.min(100, Number(p.hp||0)/Math.max(1,Number(p.hp_max||1))*100));
    const actions=(p.actions||[]).map(a=>`<button class="dao-action-btn" onclick="actThienKiep('${a.key}')"><b>${dtEsc(a.ten)}</b><small>${dtEsc(a.mo_ta)}</small></button>`).join('');
    const logs=(p.logs||[]).slice().reverse().map(x=>`<div class="dao-log-item">${dtEsc(x)}</div>`).join('') || '<div class="muted">Chưa có thiên lôi giáng xuống.</div>';
    box.classList.remove('hidden');
    box.innerHTML=`<div class="dao-trial-title"><b>🌩️ Thiên Kiếp: ${dtEsc(p.target_name||'')}</b><span>Đạo lôi ${fmtNum(p.wave||1)}/${fmtNum(p.max_wave||1)}</span></div>
    <div class="dao-progress"><i style="width:${pct}%"></i></div>
    <div class="dao-pill-line"><span class="dao-pill">Khí huyết hiện tại: ${fmtNum(p.hp||0)}/${fmtNum(p.hp_max||1)}</span><span class="dao-pill">Pháp Bảo Hộ Thân tiêu hao Linh Thạch theo số đạo lôi</span></div>
    <div class="dao-action-list">${actions}</div><div class="dao-log-list">${logs}</div>`;
}
function renderDaoTamStatus(data){
    __daoTamState=data||{};
    const ov=$('daoTamOverview');
    if(ov){
        const pct=Math.max(0,Math.min(100, Number(data?.dao_tam_percent||0)));
        ov.innerHTML=`<strong>${fmtNum(data?.dao_tam||0)}/${fmtNum(data?.dao_tam_toi_da||1000)} · ${dtEsc(data?.dao_tam_tang||'Bình Ổn')}</strong>
        <div class="dao-progress"><i style="width:${pct}%"></i></div>
        <div class="dao-stat-line"><span>Khí Vận</span><b>${fmtNum(data?.khi_van||0)}</b></div>
        <div class="dao-stat-line"><span>Nghiệp Lực</span><b>${fmtNum(data?.nghiep_luc||0)}</b></div>
        <div class="dao-stat-line"><span>Cơ Duyên</span><b>${fmtNum(data?.co_duyen||0)}</b></div>
        <div class="dao-stat-line mini"><span>Tâm Ma đã thắng</span><b>${fmtNum(data?.tam_ma_da_thang||0)}</b></div>
        <div class="dao-stat-line mini"><span>Thiên Kiếp đã vượt</span><b>${fmtNum(data?.thien_kiep_da_thang||0)}</b></div>`;
    }
    if($('daoTamBreakthroughPreview')) $('daoTamBreakthroughPreview').innerHTML = daoPreviewRows(data?.preview_breakthrough,false);
    if($('daoTamTribulationPreview')) $('daoTamTribulationPreview').innerHTML = daoPreviewRows(data?.preview_tribulation,true);
    renderTamMaPanel(data); renderThienKiepPanel(data);
    const hasTrial=!!(data?.pending_tam_ma||data?.pending_thien_kiep);
    if($('daoBreakthroughBtn')) $('daoBreakthroughBtn').disabled=hasTrial || data?.preview_breakthrough?.ready===false;
    if($('daoTribulationBtn')) $('daoTribulationBtn').disabled=hasTrial || data?.preview_tribulation?.ready===false;
    if($('daoTamHistoryHint')) $('daoTamHistoryHint').textContent = `Gần nhất ${Number((data?.history||[]).length)} biến động Đạo Tâm`;
    if($('daoTamHistory')) $('daoTamHistory').innerHTML = (data?.history||[]).map(x=>`<div class="ky-ngo-history-item"><div class="top"><b>${dtEsc(String(x.delta>=0?'+':'')+x.delta+' Đạo Tâm')}</b><small>${dtEsc(x.loai||'system')}</small></div><p>${dtEsc(x.mo_ta||'')}</p></div>`).join('') || '<div class="muted">Chưa có ghi chép.</div>';
    if($('daoTamMiniSummary')){
        const notes=[];
        if(data?.pending_tam_ma) notes.push('Tâm Ma đang chờ');
        if(data?.pending_thien_kiep) notes.push('Thiên Kiếp đang chờ');
        $('daoTamMiniSummary').textContent = `Đạo Tâm ${fmtNum(data?.dao_tam||0)}/${fmtNum(data?.dao_tam_toi_da||1000)} · ${data?.dao_tam_tang||'Bình Ổn'} · ${notes.join(' · ') || 'Tâm cảnh ổn định.'}`;
    }
}
async function loadDaoTamStatus(autoOpen=true){
    try{
        const d = await api('/api/dao-tam');
        renderDaoTamStatus(d);
        if(autoOpen) $('daoTamModal')?.classList.remove('hidden');
    }catch(e){toast(e.message,true)}
}
function openDaoTamCenter(autoLoad=true){ $('daoTamModal')?.classList.remove('hidden'); if(autoLoad!==false || !__daoTamState) loadDaoTamStatus(false); }
function closeDaoTamCenter(){ $('daoTamModal')?.classList.add('hidden'); }
async function meditateDaoTam(){
    try{
        const r=await api('/api/dao-tam/meditate',{method:'POST'});
        if(r.player){ player=r.player; renderPlayer(); }
        if(r.status) renderDaoTamStatus(r.status);
        toast(r.message,!r.ok);
    }catch(e){toast(e.message,true)}
}
async function actTamMa(action){
    try{
        const r=await api('/api/tam-ma/act/'+encodeURIComponent(action),{method:'POST'});
        if(r.player){ player=r.player; renderPlayer(); }
        if(r.status) renderDaoTamStatus(r.status);
        toast(r.message,!r.ok);
    }catch(e){toast(e.message,true)}
}
async function actThienKiep(action){
    try{
        const r=await api('/api/thien-kiep/act/'+encodeURIComponent(action),{method:'POST'});
        if(r.player){ player=r.player; renderPlayer(); }
        if(r.status) renderDaoTamStatus(r.status);
        if(r.breakthrough?.player){ player=r.breakthrough.player; renderPlayer(); }
        toast(r.message,!r.ok);
    }catch(e){toast(e.message,true)}
}
const __renderPlayerV71 = renderPlayer;
renderPlayer = function(){
    __renderPlayerV71();
    if($('daoTamMiniSummary') && player){
        $('daoTamMiniSummary').textContent = `Đạo Tâm ${fmtNum(player.dao_tam||300)}/${fmtNum(player.dao_tam_toi_da||1000)} · ${dtEsc(player.dao_tam_tang||'Bình Ổn')} · Tâm Ma ${fmtNum(player.tam_ma_da_thang||0)} · Thiên Kiếp ${fmtNum(player.thien_kiep_da_thang||0)}`;
    }
}

// ===== V72: Thần Hồn · Thần Thức =====
let __thanHonState = null;
function thanHonRewardText(x){
    const parts=[];
    if(Number(x.exp_delta||0)) parts.push(`${Number(x.exp_delta)>0?'+':''}${fmtNum(x.exp_delta)} EXP`);
    if(Number(x.than_thuc_delta||0)) parts.push(`${Number(x.than_thuc_delta)>0?'+':''}${fmtNum(x.than_thuc_delta)} Thần Thức`);
    if(Number(x.linh_thach_delta||0)) parts.push(`${Number(x.linh_thach_delta)>0?'+':''}${fmtNum(x.linh_thach_delta)} Linh Thạch`);
    return parts.join(' · ');
}
function renderThanHonStatus(data){
    __thanHonState={...(data||{}),__receivedAt:Date.now()};
    data=__thanHonState;
    const unlocked=!!data?.unlocked;
    $('thanHonLocked')?.classList.toggle('hidden',unlocked);
    $('thanHonMain')?.classList.toggle('hidden',!unlocked);
    if(!unlocked){
        if($('thanHonOverview')) $('thanHonOverview').innerHTML=`<strong>Thức Hải chưa khai mở</strong><p class="muted">${dtEsc(data?.message||'Chưa đủ cảnh giới để thức tỉnh Thần Hồn.')}</p>`;
        if($('thanHonLocked')) $('thanHonLocked').innerHTML=`Cần đạt <b>${dtEsc(data?.unlock_realm_name||('cảnh giới '+fmtNum(data?.unlock_realm_order||6)))}</b>. Khi đạt mốc, hệ thống tự thức tỉnh Thần Thức lần đầu.`;
        if($('thanHonMiniSummary')) $('thanHonMiniSummary').textContent=`Thần Hồn chưa thức tỉnh · mở tại ${data?.unlock_realm_name||'Thần Du'}.`;
        return;
    }
    const sense=Number(data.than_thuc||0), senseMax=Math.max(1,Number(data.than_thuc_toi_da||1));
    const sensePct=Math.max(0,Math.min(100,sense/senseMax*100));
    const exp=Number(data.exp||0), expNeed=Number(data.exp_need||0);
    const expPct=expNeed>0?Math.max(0,Math.min(100,exp/expNeed*100)):100;
    const b=data.bonuses||{};
    if($('thanHonOverview')) $('thanHonOverview').innerHTML=`
        <strong>Cấp ${fmtNum(data.cap||1)} · ${dtEsc(data.ten||'Thần Hồn')}</strong>
        <div class="than-hon-sense-line"><span>Thần Thức</span><b id="thanHonSenseValue">${fmtNum(sense)}/${fmtNum(senseMax)}</b></div>
        <div class="than-hon-progress"><i id="thanHonSenseBar" style="width:${sensePct}%"></i></div>
        <p class="muted">Thần Thức tự hồi theo thời gian và được dùng để dò tìm cơ duyên, tàn niệm cùng linh khí ẩn giấu.</p>`;
    const nxt=data.next||null;
    if($('thanHonProgress')) $('thanHonProgress').innerHTML=`
        <div class="dao-stat-line"><span>EXP Thần Hồn</span><b>${fmtNum(exp)}${expNeed?'/'+fmtNum(expNeed):' · Viên mãn'}</b></div>
        <div class="than-hon-progress soul-exp"><i style="width:${expPct}%"></i></div>
        <div class="dao-stat-line"><span>Cấp hiện tại</span><b>${fmtNum(data.cap||1)}/${fmtNum(data.max_cap||10)}</b></div>
        <div class="dao-stat-line"><span>Linh Thạch nâng cấp</span><b>${data.advance_cost?fmtNum(data.advance_cost):'—'}</b></div>
        <div class="dao-stat-line"><span>Cảnh giới cần cho cấp kế</span><b>${nxt?dtEsc(nxt.realm_name_yeu_cau||'—'):'Viên mãn'}</b></div>
        <div class="dao-stat-line"><span>Khu vực Thăm Dò</span><b>${dtEsc(data.map_name||'Không xác định')}</b></div>
        <div class="dao-stat-line"><span>Số lần thăm dò</span><b>${fmtNum(data.tham_do_lan||0)}</b></div>`;
    const nb=nxt?.bonuses||{};
    if($('thanHonBonuses')) $('thanHonBonuses').innerHTML=`
        <div class="dao-stat-line"><span>Công kích</span><b>+${fmtNum(b.atk_percent||0)}%${nxt?` → ${fmtNum(nb.atk_percent||0)}%`:''}</b></div>
        <div class="dao-stat-line"><span>Phòng ngự</span><b>+${fmtNum(b.def_percent||0)}%${nxt?` → ${fmtNum(nb.def_percent||0)}%`:''}</b></div>
        <div class="dao-stat-line"><span>Khí huyết</span><b>+${fmtNum(b.hp_percent||0)}%${nxt?` → ${fmtNum(nb.hp_percent||0)}%`:''}</b></div>
        <div class="dao-stat-line"><span>May mắn chiến đấu</span><b>+${fmtNum(b.may_man_bonus||0)}${nxt?` → +${fmtNum(nb.may_man_bonus||0)}`:''}</b></div>
        <div class="dao-stat-line"><span>Thần Thức tối đa</span><b>${fmtNum(senseMax)}${nxt?` → ${fmtNum(nxt.than_thuc_toi_da||senseMax)}`:''}</b></div>`;
    updateThanHonActionState();
    if($('thanHonHistoryHint')) $('thanHonHistoryHint').textContent=`${(data.history||[]).length} ghi chép gần nhất`;
    if($('thanHonHistory')) $('thanHonHistory').innerHTML=(data.history||[]).map(x=>`<div class="ky-ngo-history-item"><div class="top"><b>${dtEsc(x.loai||'Thần Hồn')}</b><small>${historyTime(x.created_at)}</small></div><p>${dtEsc(x.mo_ta||'')}</p>${thanHonRewardText(x)?`<div class="gain">${dtEsc(thanHonRewardText(x))}</div>`:''}</div>`).join('')||'<div class="muted">Chưa có ghi chép Thần Hồn.</div>';
    if($('thanHonMiniSummary')) $('thanHonMiniSummary').textContent=`Thần Hồn cấp ${fmtNum(data.cap||1)} · ${dtEsc(data.ten||'')} · Thần Thức ${fmtNum(sense)}/${fmtNum(senseMax)}`;
}
function thanHonRemaining(field){
    const st=__thanHonState||{};
    const base=Number(st[field]||0);
    const elapsed=Math.floor((Date.now()-Number(st.__receivedAt||Date.now()))/1000);
    return Math.max(0,base-elapsed);
}
function formatShortTime(sec){
    sec=Math.max(0,Math.floor(Number(sec||0)));
    const h=Math.floor(sec/3600),m=Math.floor((sec%3600)/60),s=sec%60;
    return h>0?`${h}h ${String(m).padStart(2,'0')}m`:`${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`;
}
function thanHonEstimatedSense(){
    const st=__thanHonState||{};
    const base=Number(st.than_thuc||0), max=Number(st.than_thuc_toi_da||base);
    const interval=Math.max(1,Number(st.regen_interval_seconds||60)), amount=Math.max(0,Number(st.regen_amount||0));
    const elapsed=Math.max(0,Math.floor((Date.now()-Number(st.__receivedAt||Date.now()))/1000));
    return Math.min(max,base+Math.floor(elapsed/interval)*amount);
}
function updateThanHonActionState(){
    const st=__thanHonState||{}; if(!st.unlocked) return;
    const cd=thanHonRemaining('luyen_than_cooldown');
    const full=thanHonRemaining('seconds_to_full');
    const sense=thanHonEstimatedSense(), senseMax=Number(st.than_thuc_toi_da||sense), cost=Number(st.tham_do_cost||30);
    const energy=Number(st.noi_nang||0), energyCost=Number(st.luyen_than_noi_nang_cost||0), retreat=!!st.is_retreating;
    const lbtn=$('thanHonLuyenBtn'), ebtn=$('thanHonExploreBtn'), abtn=$('thanHonAdvanceBtn');
    if($('thanHonSenseValue')) $('thanHonSenseValue').textContent=`${fmtNum(sense)}/${fmtNum(senseMax)}`;
    if($('thanHonSenseBar')) $('thanHonSenseBar').style.width=`${senseMax?Math.min(100,sense/senseMax*100):0}%`;
    if($('thanHonMiniSummary')) $('thanHonMiniSummary').textContent=`Thần Hồn cấp ${fmtNum(st.cap||1)} · ${dtEsc(st.ten||'')} · Thần Thức ${fmtNum(sense)}/${fmtNum(senseMax)}`;
    if(lbtn){
        lbtn.disabled=retreat||cd>0||energy<energyCost;
        lbtn.textContent=cd>0?`🧘 Luyện Thần (${formatShortTime(cd)})`:'🧘 Luyện Thần';
        lbtn.title=retreat?'Đang Bế Quan':(energy<energyCost?`Thiếu ${fmtNum(energyCost-energy)} Nội Năng`:'');
    }
    if(ebtn){ebtn.disabled=retreat||sense<cost;ebtn.title=retreat?'Đang Bế Quan':(sense<cost?`Thiếu ${fmtNum(cost-sense)} Thần Thức`:'');}
    if(abtn){abtn.disabled=retreat||!st.can_advance;abtn.title=retreat?'Đang Bế Quan':(!st.advance_realm_ok&&st.next?`Cần ${st.next.realm_name_yeu_cau}`:(!st.can_advance?'Chưa đủ EXP/Linh Thạch hoặc cảnh giới':''));}
    if($('thanHonActionHint')) $('thanHonActionHint').innerHTML=`${retreat?'<b>Đang Bế Quan — các thao tác chủ động Thần Hồn tạm khóa.</b><br>':''}Luyện Thần tốn <b>${fmtNum(energyCost)} Nội Năng</b> · ${cd>0?`hồi chiêu <b>${formatShortTime(cd)}</b>`:(energy<energyCost?`<b>thiếu ${fmtNum(energyCost-energy)} Nội Năng</b>`:'<b class="history-gain">đã sẵn sàng</b>')}. Thăm dò tốn <b>${fmtNum(cost)} Thần Thức</b>. ${full>0?`Thức Hải đầy sau khoảng <b>${formatShortTime(full)}</b>. `:'Thức Hải đã đầy. '}${st.next&&!st.advance_realm_ok?`<b>Cấp kế cần ${dtEsc(st.next.realm_name_yeu_cau||'cảnh giới cao hơn')}.</b>`:(st.can_advance?'<b class="history-gain">Có thể nâng cấp Thần Hồn.</b>':'')}`;
}
setInterval(()=>{ if(__thanHonState?.unlocked && !$('thanHonModal')?.classList.contains('hidden')) updateThanHonActionState(); },1000);

async function loadThanHonStatus(autoOpen=true){
    try{
        const d=await api('/api/than-hon');
        renderThanHonStatus(d);
        if(autoOpen) $('thanHonModal')?.classList.remove('hidden');
    }catch(e){toast(e.message,true)}
}
function openThanHonCenter(){ $('thanHonModal')?.classList.remove('hidden'); loadThanHonStatus(false); }
function closeThanHonCenter(){ $('thanHonModal')?.classList.add('hidden'); }
async function luyenThan(){
    try{
        const r=await api('/api/than-hon/luyen-than',{method:'POST'});
        if(r.player){player=r.player;renderPlayer()}
        if(r.status) renderThanHonStatus(r.status);
        toast(r.message,!r.ok);
    }catch(e){toast(e.message,true)}
}
async function thamDoThanThuc(){
    try{
        const r=await api('/api/than-hon/tham-do',{method:'POST'});
        if(r.player){player=r.player;renderPlayer()}
        if(r.status) renderThanHonStatus(r.status);
        const rewards=(r.rewards||[]).join(' · ');
        toast(`${r.message||'Thăm dò hoàn tất.'}${rewards?' '+rewards:''}`,!r.ok);
    }catch(e){toast(e.message,true)}
}
async function nangCapThanHon(){
    try{
        const r=await api('/api/than-hon/nang-cap',{method:'POST'});
        if(r.player){player=r.player;renderPlayer()}
        if(r.status) renderThanHonStatus(r.status);
        toast(r.message,!r.ok);
        loadDaoTamStatus(false).catch(()=>{});
    }catch(e){toast(e.message,true)}
}
const __renderPlayerV72 = renderPlayer;
renderPlayer = function(){
    __renderPlayerV72();
    if($('thanHonMiniSummary') && player){
        const cap=Number(player.nguyen_than_cap||0);
        $('thanHonMiniSummary').textContent=cap>0
            ? `Thần Hồn cấp ${fmtNum(cap)} · Thần Thức ${fmtNum(player.than_thuc||0)}/${fmtNum(player.than_thuc_toi_da||0)}`
            : 'Thần Hồn chưa thức tỉnh · đạt Thần Du để khai mở Thần Thức.';
    }
}


// =====================================================================
// V99 · UX: hộp xác nhận trong game, menu Tùy chọn, dock điện thoại theo nhóm
// =====================================================================

// ----- Hộp xác nhận thay cho confirm() của trình duyệt -----
// ttConfirm('Câu hỏi?') hoặc ttConfirm({title, message, confirmText, cancelText, danger, hold})
// Trả về Promise<boolean>. hold:true = phải nhấn giữ nút 1 giây (dùng cho hành động không hoàn tác).
const TT_HOLD_MS = 1000;
let __ttConfirmResolve = null;
function ttConfirm(opts) {
    const o = typeof opts === 'string' ? { message: opts } : (opts || {});
    const root = $('ttConfirm');
    if (!root) return Promise.resolve(window.confirm(o.message || o.title || 'Xác nhận?'));
    if (__ttConfirmResolve) { const prev = __ttConfirmResolve; __ttConfirmResolve = null; prev(false); }
    const ok = $('ttConfirmOk'), cancel = $('ttConfirmCancel'), hint = $('ttConfirmHint');
    const prevFocus = document.activeElement;
    $('ttConfirmTitle').textContent = o.title || 'Xác nhận';
    const msg = $('ttConfirmMsg');
    msg.textContent = o.message || '';
    msg.hidden = !o.message;
    ok.querySelector('span').textContent = o.confirmText || 'Đồng ý';
    cancel.textContent = o.cancelText || 'Hủy';
    ok.className = o.danger ? 'red' : 'gold';
    ok.classList.toggle('tt-hold', !!o.hold);
    hint.hidden = !o.hold;
    root.classList.toggle('danger', !!o.danger);
    root.hidden = false;
    document.body.classList.add('tt-confirm-open');
    requestAnimationFrame(() => root.classList.add('show'));

    return new Promise(resolve => {
        let holdTimer = 0;
        const cleanup = (val) => {
            clearTimeout(holdTimer);
            ok.classList.remove('holding');
            root.classList.remove('show');
            document.body.classList.remove('tt-confirm-open');
            setTimeout(() => { if (!__ttConfirmResolve) root.hidden = true; }, 160);
            ok.onclick = cancel.onclick = null;
            ok.onpointerdown = ok.onpointerup = ok.onpointerleave = ok.onpointercancel = null;
            ok.onkeydown = ok.onkeyup = null;
            root.onkeydown = null;
            root.querySelector('[data-tt-cancel]').onclick = null;
            if (prevFocus && prevFocus.focus) { try { prevFocus.focus({ preventScroll: true }); } catch (e) { } }
            resolve(val);
        };
        __ttConfirmResolve = (v) => cleanup(v);
        const done = (v) => { if (__ttConfirmResolve) { __ttConfirmResolve = null; cleanup(v); } };
        const startHold = () => {
            if (!o.hold || holdTimer) return;
            ok.classList.add('holding');
            holdTimer = setTimeout(() => { holdTimer = 0; done(true); }, TT_HOLD_MS);
        };
        const stopHold = () => {
            if (!o.hold) return;
            clearTimeout(holdTimer); holdTimer = 0;
            ok.classList.remove('holding');
        };
        if (o.hold) {
            ok.onpointerdown = (e) => { e.preventDefault(); startHold(); };
            ok.onpointerup = ok.onpointerleave = ok.onpointercancel = stopHold;
            ok.onkeydown = (e) => { if ((e.key === 'Enter' || e.key === ' ') && !e.repeat) { e.preventDefault(); startHold(); } };
            ok.onkeyup = (e) => { if (e.key === 'Enter' || e.key === ' ') stopHold(); };
            ok.onclick = (e) => e.preventDefault();
        } else {
            ok.onclick = () => done(true);
        }
        cancel.onclick = () => done(false);
        root.querySelector('[data-tt-cancel]').onclick = () => done(false);
        root.onkeydown = (e) => {
            if (e.key === 'Escape') { e.preventDefault(); done(false); }
            if (e.key === 'Tab') {
                e.preventDefault();
                (document.activeElement === ok ? cancel : ok).focus();
            }
        };
        setTimeout(() => (o.danger ? cancel : ok).focus({ preventScroll: true }), 30);
    });
}

async function ttLogout() {
    if (await ttConfirm({ title: 'Thoát tài khoản', message: 'Bạn sẽ quay về màn hình đăng nhập.', confirmText: 'Thoát', cancelText: 'Ở lại' })) logout();
}

// ----- Menu Tùy chọn (máy tính: thả xuống; điện thoại: bảng trượt từ dưới) -----
function ttIsMobileNav() { return window.matchMedia('(max-width: 900px)').matches; }

function ttCloseSheets() {
    const sb = $('ttSidebar'), menu = $('ttMenu');
    document.body.classList.remove('tt-sheet-open', 'tt-menu-open', 'tt-sheet-instant');
    if (sb) delete sb.dataset.openGroup;
    if (menu) menu.hidden = true;
    $('ttMenuBtn')?.setAttribute('aria-expanded', 'false');
    document.querySelectorAll('.tt-dock-btn').forEach(b => b.setAttribute('aria-expanded', 'false'));
    ttSyncDock();
}

function ttToggleMenu(force) {
    const menu = $('ttMenu');
    if (!menu) return;
    const open = force ?? menu.hidden;
    ttCloseSheets();
    if (!open) return;
    menu.hidden = false;
    document.body.classList.add('tt-menu-open');
    $('ttMenuBtn')?.setAttribute('aria-expanded', 'true');
    document.querySelector('.tt-dock-btn[data-group="more"]')?.setAttribute('aria-expanded', 'true');
    ttSyncDock('more');
    setTimeout(() => menu.querySelector('.tt-menu-item:not([hidden])')?.focus({ preventScroll: true }), 30);
}

// ----- Dock điện thoại: 5 nhóm có chữ, bấm mở bảng chọn mục con -----
function ttOpenGroup(group, instant = false) {
    const sb = $('ttSidebar');
    if (!sb) return;
    if (group === 'more') {
        // "Thêm" = Lịch Sử + các tùy chọn tài khoản
        const isOpen = document.body.classList.contains('tt-menu-open');
        if (isOpen && !instant) { ttCloseSheets(); return; }
        ttToggleMenu(true);
        return;
    }
    const already = document.body.classList.contains('tt-sheet-open') && sb.dataset.openGroup === group;
    ttCloseSheets();
    if (already && !instant) return;
    sb.dataset.openGroup = group;
    document.body.classList.add('tt-sheet-open');
    if (instant) document.body.classList.add('tt-sheet-instant');
    document.querySelector(`.tt-dock-btn[data-group="${group}"]`)?.setAttribute('aria-expanded', 'true');
    ttSyncDock(group);
    if (!instant) setTimeout(() => sb.querySelector(`.nav-group[data-group="${group}"] .nav:not(.hidden)`)?.focus({ preventScroll: true }), 30);
}

function ttGroupOfPage(page) {
    const nav = document.querySelector(`.nav[data-page="${page}"]`);
    return nav?.closest('.nav-group')?.dataset.group || '';
}

function ttSyncDock(openGroup) {
    const activePage = document.querySelector('.nav.active')?.dataset.page;
    const current = ttGroupOfPage(activePage);
    document.querySelectorAll('.tt-dock-btn').forEach(b => {
        b.classList.toggle('active', b.dataset.group === current);
        b.classList.toggle('open', !!openGroup && b.dataset.group === openGroup);
    });
}

// Hướng dẫn tân thủ trỏ vào .nav[data-page=...]: trên điện thoại phải mở đúng nhóm trước.
window.ttRevealForSelector = function (selector) {
    if (!ttIsMobileNav()) return;
    const m = String(selector || '').match(/\.nav\[data-page="([a-z-]+)"\]/);
    if (!m) {
        // Bước hướng dẫn tiếp theo không trỏ vào menu: đóng bảng đã tự mở trước đó.
        if (window.__ttRevealOpened) { window.__ttRevealOpened = false; ttCloseSheets(); }
        return;
    }
    const g = ttGroupOfPage(m[1]);
    if (!g || g === 'more') return;
    const sb = $('ttSidebar');
    if (document.body.classList.contains('tt-sheet-open') && sb?.dataset.openGroup === g) return;
    ttOpenGroup(g, true);
    window.__ttRevealOpened = true;
};

(function initTtNav() {
    document.querySelectorAll('.tt-dock-btn').forEach(b => {
        b.setAttribute('aria-expanded', 'false');
        b.addEventListener('click', () => ttOpenGroup(b.dataset.group));
    });
    // Mở trang xong thì đóng bảng chọn và cập nhật nút dock đang sáng.
    if (typeof openPage === 'function' && !openPage.__ttWrapped) {
        const orig = openPage;
        openPage = function (name) {
            const r = orig.apply(this, arguments);
            ttCloseSheets();
            return r;
        };
        openPage.__ttWrapped = true;
    }
    document.addEventListener('keydown', (e) => {
        if (e.key !== 'Escape') return;
        if (!$('ttConfirm')?.hidden) return;
        if (document.body.classList.contains('tt-sheet-open') || document.body.classList.contains('tt-menu-open')) {
            ttCloseSheets();
            $('ttMenuBtn')?.focus({ preventScroll: true });
        }
    });
    document.addEventListener('click', (e) => {
        if (!document.body.classList.contains('tt-menu-open')) return;
        if (e.target.closest('#ttMenu, #ttMenuBtn, .tt-dock-btn')) return;
        ttCloseSheets();
    });
    window.addEventListener('resize', () => {
        if (!ttIsMobileNav() && document.body.classList.contains('tt-sheet-open')) ttCloseSheets();
    });
    ttSyncDock();
})();


// =====================================================================
// V100 · UX phần 2: việc nên làm tiếp, chấm báo, giải thích chỉ số,
// cài đặt âm thanh & chiến đấu, trạng thái chờ/trống
// =====================================================================

// ----- Cài đặt người chơi (lưu localStorage, đọc được từ rất sớm vì là function hoisted) -----
function ttSettings() {
    if (window.__ttSettingsCache) return window.__ttSettingsCache;
    const def = { musicVol: 0.35, sfxVol: 1, shake: true, speed: 1, skipAnim: false };
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem('tt_settings_v100') || '{}') || {}; } catch (e) { saved = {}; }
    const s = Object.assign({}, def, saved);
    s.musicVol = Math.max(0, Math.min(1, Number(s.musicVol)));
    s.sfxVol = Math.max(0, Math.min(1, Number(s.sfxVol)));
    s.speed = Number(s.speed) === 2 ? 2 : 1;
    s.shake = s.shake !== false;
    s.skipAnim = !!s.skipAnim;
    s.dmgPopup = s.dmgPopup !== false;
    window.__ttSettingsCache = s;
    return s;
}
function ttSaveSettings(patch) {
    const s = Object.assign(ttSettings(), patch || {});
    window.__ttSettingsCache = s;
    try { localStorage.setItem('tt_settings_v100', JSON.stringify(s)); } catch (e) { }
    ttApplySettings();
}
function ttApplySettings() {
    const s = ttSettings();
    document.body.classList.toggle('tt-no-shake', !s.shake || s.skipAnim);
    document.body.classList.toggle('tt-speed-2', s.speed === 2);
    document.body.classList.toggle('tt-skip-anim', s.skipAnim);
    const audio = $('bgMusic');
    if (audio) audio.volume = s.musicVol;
    if (typeof __battleSfxGain !== 'undefined' && __battleSfxGain) __battleSfxGain.gain.value = s.sfxVol;
}
function ttSyncSettingsUi() {
    const s = ttSettings();
    const mv = $('ttMusicVol'), sv = $('ttSfxVol');
    if (mv) { mv.value = Math.round(s.musicVol * 100); $('ttMusicVolOut').textContent = mv.value + '%'; }
    if (sv) { sv.value = Math.round(s.sfxVol * 100); $('ttSfxVolOut').textContent = sv.value + '%'; }
    $('ttShakeToggle')?.setAttribute('aria-checked', String(s.shake));
    $('ttSkipToggle')?.setAttribute('aria-checked', String(s.skipAnim));
    $('ttDmgToggle')?.setAttribute('aria-checked', String(s.dmgPopup));
    document.querySelectorAll('.tt-seg [data-speed]').forEach(b => b.setAttribute('aria-checked', String(Number(b.dataset.speed) === s.speed)));
}
function ttOpenSettings() {
    const m = $('ttSettingsModal');
    if (!m) return;
    ttHideTerm();
    ttSyncSettingsUi();
    m.classList.remove('hidden');
    setTimeout(() => $('ttMusicVol')?.focus({ preventScroll: true }), 30);
}
function ttCloseSettings() { $('ttSettingsModal')?.classList.add('hidden'); }
(function initTtSettings() {
    ttApplySettings();
    const mv = $('ttMusicVol'), sv = $('ttSfxVol');
    mv?.addEventListener('input', () => {
        $('ttMusicVolOut').textContent = mv.value + '%';
        ttSaveSettings({ musicVol: Number(mv.value) / 100 });
        const audio = $('bgMusic');
        if (audio && Number(mv.value) > 0 && audio.muted && typeof toggleMusic === 'function') toggleMusic();
    });
    sv?.addEventListener('input', () => { $('ttSfxVolOut').textContent = sv.value + '%'; ttSaveSettings({ sfxVol: Number(sv.value) / 100 }); });
    sv?.addEventListener('change', () => { if (Number(sv.value) > 0) playBattleSfx('attack', 'impact'); });
    $('ttShakeToggle')?.addEventListener('click', () => { ttSaveSettings({ shake: !ttSettings().shake }); ttSyncSettingsUi(); });
    $('ttSkipToggle')?.addEventListener('click', () => { ttSaveSettings({ skipAnim: !ttSettings().skipAnim }); ttSyncSettingsUi(); });
    $('ttDmgToggle')?.addEventListener('click', () => ttSetCombatToasts(!ttSettings().dmgPopup));
    document.querySelectorAll('.tt-seg [data-speed]').forEach(b => b.addEventListener('click', () => { ttSaveSettings({ speed: Number(b.dataset.speed) }); ttSyncSettingsUi(); }));
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('ttSettingsModal')?.classList.contains('hidden')) ttCloseSettings(); });
})();

// ----- Trạng thái trống có hướng dẫn -----
function ttEmpty(title, hint = '', actionLabel = '', actionJs = '') {
    const esc = (v) => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    return `<div class="tt-empty"><b>${esc(title)}</b>${hint ? `<p>${esc(hint)}</p>` : ''}${actionLabel ? `<button type="button" class="ghost small" onclick="${esc(actionJs)}">${esc(actionLabel)}</button>` : ''}</div>`;
}

// ----- Trạng thái đang tải: gỡ khung chờ khi nội dung thật được ghi vào -----
(function initTtLoading() {
    document.querySelectorAll('.tt-loading').forEach(el => {
        const done = () => { el.classList.remove('tt-loading'); el.removeAttribute('aria-busy'); obs.disconnect(); };
        const obs = new MutationObserver(done);
        obs.observe(el, { childList: true, characterData: true, subtree: true });
        setTimeout(done, 15000);
    });
})();

// ----- Giải thích chỉ số: chạm vào ô chỉ số để xem -----
const TT_GLOSSARY = {
    'EXP tu vi': 'Tu vi tích lũy ở cảnh giới hiện tại. Đủ tu vi để Thăng tầng hoặc Đột Phá. Nhận từ Tu luyện, Bế Quan, Lịch Luyện và Bí Cảnh.',
    'Tiền tệ': 'Linh Thạch và các loại tiền khác. Chạm để xem chi tiết từng loại.',
    'Chiến lực': 'Sức tấn công. Càng cao, mỗi đòn đánh và kỹ năng gây càng nhiều sát thương.',
    'Phòng ngự': 'Khả năng chống đỡ, giúp giảm sát thương nhận vào.',
    'Khí huyết': 'Máu hiện tại / tối đa. Về 0 là thua trận. Dùng đan dược để hồi phục trước khi chiến đấu.',
    'Nội năng': 'Năng lượng để thi triển kỹ năng. Mỗi kỹ năng tiêu hao một lượng Nội năng.',
    'Thân pháp': 'Tốc độ trong chiến đấu, so với chỉ số Tốc của đối thủ.',
    'Tỷ lệ bạo kích': 'Khả năng một đòn đánh trở thành bạo kích.',
    'Sát thương bạo kích': 'Sát thương của đòn bạo kích so với đòn thường. 150% nghĩa là gấp 1,5 lần.',
    'Khí vận': 'Vận may của tu sĩ. Có thể tăng nhờ trang bị, lựa chọn trong Kỳ Ngộ và Thần Thức Thăm Dò.',
    'Linh căn': 'Thiên phú ngũ hành (Kim, Mộc, Thủy, Hỏa, Thổ). Chỉ thức tỉnh một lần, ảnh hưởng tốc độ tu luyện và hệ kỹ năng phù hợp.',
    'Thể chất': 'Thể chất đặc biệt của tu sĩ. Tiến hóa Thể Chất sẽ đưa tu vi về lại từ đầu, hãy đọc kỹ trước khi làm.',
    'Cơ Duyên': 'Cần đủ 100 Cơ Duyên để Đột Phá đại cảnh giới. Nhận từ Kỳ Ngộ và nhiều hoạt động khác.'
};
function ttHideTerm() { const p = $('ttTermPop'); if (p) p.hidden = true; document.querySelectorAll('[data-tt-term][aria-expanded="true"]').forEach(x => x.setAttribute('aria-expanded', 'false')); }
function ttShowTerm(el) {
    const term = el.dataset.ttTerm, text = TT_GLOSSARY[term];
    const pop = $('ttTermPop');
    if (!pop || !text) return;
    const wasOpen = el.getAttribute('aria-expanded') === 'true';
    ttHideTerm();
    if (wasOpen) return;
    pop.innerHTML = '';
    const b = document.createElement('b'); b.textContent = term;
    const p = document.createElement('p'); p.textContent = text;
    pop.append(b, p);
    pop.hidden = false;
    el.setAttribute('aria-expanded', 'true');
    window.__ttTermY = window.scrollY;
    const r = el.getBoundingClientRect();
    const w = Math.min(300, window.innerWidth - 16);
    pop.style.width = w + 'px';
    const left = Math.max(8, Math.min(window.innerWidth - w - 8, r.left + r.width / 2 - w / 2));
    const below = r.bottom + 8 + pop.offsetHeight < window.innerHeight - 70;
    pop.style.left = left + 'px';
    pop.style.top = (below ? r.bottom + 8 : Math.max(8, r.top - pop.offsetHeight - 8)) + 'px';
}
(function initTtGlossary() {
    const mark = (el, term) => {
        if (!TT_GLOSSARY[term] || el.dataset.ttTerm) return;
        el.dataset.ttTerm = term;
        el.classList.add('tt-has-term');
        if (!el.hasAttribute('tabindex')) el.tabIndex = 0;
        el.setAttribute('aria-expanded', 'false');
        el.setAttribute('aria-describedby', 'ttTermPop');
    };
    document.querySelectorAll('#page-home .stats > div').forEach(div => {
        const label = div.querySelector('small')?.textContent.trim();
        if (label === 'Tiền tệ') return; // ô này đã mở popup tiền tệ
        mark(div, label);
    });
    const lc = $('linhCan'); if (lc) mark(lc, 'Linh căn');
    const fate = $('fateText'); if (fate) mark(fate, 'Cơ Duyên');
    document.addEventListener('click', e => {
        const t = e.target.closest('[data-tt-term]');
        if (t && !e.target.closest('button:not([data-tt-term]), a')) {
            if (t.id === 'linhCan' && !t.classList.contains('is-awakened')) { ttShowTerm(t); return; }
            if (t.id !== 'linhCan') { ttShowTerm(t); return; }
        }
        if (!e.target.closest('#ttTermPop')) ttHideTerm();
    });
    document.addEventListener('keydown', e => {
        const t = e.target.closest?.('[data-tt-term]');
        if (t && (e.key === 'Enter' || e.key === ' ') && t.tagName !== 'BUTTON') { e.preventDefault(); ttShowTerm(t); }
        if (e.key === 'Escape') ttHideTerm();
    });
    window.addEventListener('scroll', () => {
        const pop = $('ttTermPop');
        if (!pop || pop.hidden) return;
        if (Math.abs(window.scrollY - (window.__ttTermY || 0)) > 40) ttHideTerm();
    }, { passive: true, capture: true });
    window.addEventListener('resize', ttHideTerm);
})();

// ----- Việc nên làm tiếp + chấm báo phần thưởng -----
let __ttClaimState = { quest: null, checkin: false, daily: 0, at: 0 };
let __ttClaimBusy = false;
let __ttNextHidden = false;
try { __ttNextHidden = sessionStorage.getItem('tt_next_hidden') === '1'; } catch (e) { }

async function ttRefreshClaims(force = false) {
    if (!token || __ttClaimBusy) return;
    if (!force && Date.now() - __ttClaimState.at < 90000) return;
    if (document.hidden && !force) return;
    __ttClaimBusy = true;
    try {
        const [q, w] = await Promise.allSettled([api('/api/quests?_=' + Date.now()), api('/api/welfare?_=' + Date.now())]);
        if (q.status === 'fulfilled') {
            const cur = q.value?.current;
            __ttClaimState.quest = cur && Number(cur.trang_thai) === 2 ? cur : null;
        }
        if (w.status === 'fulfilled') {
            const rows = w.value?.daily?.rows || [];
            __ttClaimState.daily = rows.filter(x => Number(x.trang_thai) === 2).length;
            __ttClaimState.checkin = !!w.value?.checkin?.can_claim;
        }
        __ttClaimState.at = Date.now();
    } catch (e) { }
    __ttClaimBusy = false;
    ttRenderBadges();
    ttRenderNextActions();
}

function ttSetDot(el, on, label) {
    if (!el) return;
    let d = el.querySelector(':scope > .tt-dot');
    if (on && !d) { d = document.createElement('i'); d.className = 'tt-dot'; el.appendChild(d); }
    if (d) { d.hidden = !on; d.setAttribute('aria-hidden', 'true'); }
    if (label) {
        const base = el.dataset.ttBaseLabel || el.textContent.trim();
        el.dataset.ttBaseLabel = base;
        if (on) el.setAttribute('aria-label', `${base} (${label})`); else el.removeAttribute('aria-label');
    }
}
function ttRenderBadges() {
    const st = __ttClaimState;
    const welfare = st.checkin || st.daily > 0;
    ttSetDot(document.querySelector('.nav[data-page="quests"]'), !!st.quest, 'có thưởng chờ nhận');
    ttSetDot(document.querySelector('.nav[data-page="welfare"]'), welfare, 'có thưởng chờ nhận');
    ttSetDot(document.querySelector('.tt-dock-btn[data-group="reward"]'), !!st.quest || welfare, 'có thưởng chờ nhận');
}

function ttNextActionList() {
    const out = [];
    if (!player) return out;
    const c = player.cultivation || {};
    const st = __ttClaimState;
    if (st.quest) out.push({ tone: 'gold', text: `Lộ Trình Nhập Môn: "${st.quest.ten || 'nhiệm vụ hiện tại'}" đã xong, có thưởng chờ nhận.`, label: 'Nhận thưởng', run: () => claimQuestReward(Number(st.quest.id)).then(() => ttRefreshClaims(true)) });
    if (st.checkin) out.push({ tone: 'gold', text: 'Hôm nay chưa điểm danh.', label: 'Điểm danh', run: () => Promise.resolve(claimDailyCheckin()).then(() => ttRefreshClaims(true)) });
    if (st.daily > 0) out.push({ tone: 'gold', text: `${st.daily} nhiệm vụ hằng ngày đã xong, chờ nhận thưởng.`, label: 'Mở Phúc Lợi', run: () => openPage('welfare') });
    if (!player.linh_can_da_thuc_tinh) out.push({ tone: 'purple', text: 'Chưa thức tỉnh Linh Căn. Linh Căn quyết định hệ tu luyện của bạn.', label: 'Thức tỉnh', run: () => $('awakenLinhCan')?.click() });
    if (!c.retreat?.active) {
        if (c.action === 'breakthrough' && c.can_breakthrough) out.push({ tone: 'blue', text: 'Đã đủ điều kiện Đột Phá cảnh giới.', label: 'Đột Phá', run: () => doBreakthrough() });
        else if (c.action === 'stage_up') out.push({ tone: 'blue', text: 'Tu vi đã đủ để Thăng tầng.', label: 'Thăng tầng', run: () => doStageUp() });
        else if (c.action === 'cultivate' && !c.cooldown && !player.cultivate_cd) out.push({ tone: 'ghost', text: 'Linh khí đã đầy, có thể tu luyện.', label: 'Tu luyện', run: () => doCultivate() });
    }
    const hp = Number(player.hp || 0), hpMax = Math.max(1, Number(player.hp_max || 1));
    if (hp / hpMax < 0.3) out.push({ tone: 'red', text: `Khí huyết thấp (${hp.toLocaleString('vi-VN')}/${hpMax.toLocaleString('vi-VN')}). Nên hồi phục trước khi Lịch Luyện.`, label: 'Mở Giới Chỉ', run: () => openPage('inventory') });
    return out.slice(0, 3);
}
function ttRenderNextActions() {
    const box = $('ttNextActions'), list = $('ttNextList');
    if (!box || !list) return;
    const items = __ttNextHidden ? [] : ttNextActionList();
    box.hidden = !items.length;
    list.innerHTML = '';
    items.forEach(it => {
        const row = document.createElement('div');
        row.className = 'tt-next-item tone-' + it.tone;
        const p = document.createElement('p'); p.textContent = it.text;
        const b = document.createElement('button');
        b.type = 'button';
        b.className = (it.tone === 'ghost' ? 'ghost' : it.tone) + ' small';
        b.textContent = it.label;
        b.addEventListener('click', async () => {
            b.disabled = true;
            try { await it.run(); } catch (e) { }
            b.disabled = false;
            ttRenderNextActions();
        });
        row.append(p, b);
        list.appendChild(row);
    });
}
function ttHideNextActions() {
    __ttNextHidden = true;
    try { sessionStorage.setItem('tt_next_hidden', '1'); } catch (e) { }
    ttRenderNextActions();
}
(function initTtNextActions() {
    if (typeof renderPlayer === 'function' && !renderPlayer.__ttNext) {
        const orig = renderPlayer;
        renderPlayer = function () {
            const r = orig.apply(this, arguments);
            try { ttRenderNextActions(); ttRefreshClaims(false); } catch (e) { }
            return r;
        };
        renderPlayer.__ttNext = true;
    }
    // Nhận thưởng ở trang Phúc Lợi/Nhiệm Vụ xong thì cập nhật chấm báo ngay.
    ['claimQuestReward', 'claimDailyQuest', 'claimDailyCheckin'].forEach(name => {
        const fn = window[name];
        if (typeof fn !== 'function' || fn.__ttClaim) return;
        const wrapped = async function () { const r = await fn.apply(this, arguments); ttRefreshClaims(true); return r; };
        wrapped.__ttClaim = true;
        window[name] = wrapped;
    });
    document.addEventListener('visibilitychange', () => { if (!document.hidden) ttRefreshClaims(false); });
    setInterval(() => { if ($('page-home')?.classList.contains('active')) ttRenderNextActions(); }, 15000);
})();


// =====================================================================
// V104 · Lịch Luyện: thu gọn khu vực · Truyền Tống · Chiến Trường · Tổ Đội
// =====================================================================
const TT_MAP_FOLD_KEY = 'tt_map_folds_v104';
const bfSleep = ms => new Promise(r => setTimeout(r, ms));
const bfNum = v => Number(v || 0).toLocaleString('vi-VN');

// ---------- 1. Thu gọn / mở rộng Thế Giới và Khu Vực ----------
function mapFoldSaved() {
    try {
        const raw = JSON.parse(localStorage.getItem(TT_MAP_FOLD_KEY) || 'null');
        return Array.isArray(raw) ? new Set(raw.map(String)) : null;
    } catch (e) { return null; }
}
function mapFoldSave(set) {
    try { localStorage.setItem(TT_MAP_FOLD_KEY, JSON.stringify([...set])); } catch (e) { }
}
function mapFoldDefault() {
    // Lần đầu: chỉ mở Thế Giới / Khu Vực chứa vị trí hiện tại.
    const open = new Set();
    for (const w of (__mapData?.the_gioi || [])) {
        if ((w.ban_do || []).some(m => m.dang_o_day)) open.add('w' + w.id);
        for (const k of (w.khu_vuc || [])) if ((k.ban_do || []).some(m => m.dang_o_day)) { open.add('w' + w.id); open.add('k' + k.id); }
    }
    return open;
}
function mapFoldOpenSet() { return mapFoldSaved() || mapFoldDefault(); }
function mapFoldButton(key, open, title, range, count, here, sub) {
    return `<button type="button" class="map-fold${sub ? ' map-fold-sub' : ''}" aria-expanded="${open ? 'true' : 'false'}" aria-controls="mapFold-${key}" onclick="toggleMapFold('${key}')">
        <span class="map-fold-caret" aria-hidden="true"></span>
        <span class="map-fold-title">${esc(title)}</span>
        <small>${esc(range)}</small>
        ${here ? '<span class="map-fold-here" title="Bạn đang ở đây">📍</span>' : ''}
        <em class="map-fold-count">${count} bản đồ</em>
    </button>`;
}
function renderMapTree() {
    const tree = $('worldMapTree');
    if (!tree || !__mapData?.the_gioi) return;
    const open = mapFoldOpenSet();
    tree.innerHTML = __mapData.the_gioi.map(w => {
        const regions = w.khu_vuc || [];
        const all = [...(w.ban_do || []), ...regions.flatMap(k => k.ban_do || [])];
        const wk = 'w' + w.id, wOpen = open.has(wk);
        const regionHtml = regions.map(k => {
            const kk = 'k' + k.id, kOpen = open.has(kk), maps = k.ban_do || [];
            return `<div class="map-region" data-fold="${kk}">
                ${mapFoldButton(kk, kOpen, k.ten, realmRange(k), maps.length, maps.some(m => m.dang_o_day), true)}
                <div class="map-fold-body" id="mapFold-${kk}"${kOpen ? '' : ' hidden'}><div class="map-buttons">${maps.map(mapButton).join('')}</div></div>
            </div>`;
        }).join('');
        return `<div class="map-world" data-fold="${wk}">
            ${mapFoldButton(wk, wOpen, w.ten, realmRange(w), all.length, all.some(m => m.dang_o_day), false)}
            <div class="map-fold-body" id="mapFold-${wk}"${wOpen ? '' : ' hidden'}>
                ${(w.ban_do || []).length ? `<div class="map-buttons">${(w.ban_do || []).map(mapButton).join('')}</div>` : ''}
                ${regionHtml}
            </div>
        </div>`;
    }).join('');
}
function setMapFold(key, open) {
    const body = $('mapFold-' + key);
    const btn = document.querySelector(`[aria-controls="mapFold-${key}"]`);
    if (body) body.hidden = !open;
    if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
}
function toggleMapFold(key) {
    const set = mapFoldOpenSet();
    const open = !set.has(key);
    if (open) set.add(key); else set.delete(key);
    mapFoldSave(set);
    setMapFold(key, open);
}
function setAllMapFolds(open) {
    const set = new Set();
    if (open) for (const w of (__mapData?.the_gioi || [])) { set.add('w' + w.id); for (const k of (w.khu_vuc || [])) set.add('k' + k.id); }
    mapFoldSave(set);
    renderMapTree();
}
function focusCurrentMapFold() {
    const set = mapFoldOpenSet();
    for (const k of mapFoldDefault()) set.add(k);
    mapFoldSave(set);
    renderMapTree();
    requestAnimationFrame(() => document.querySelector('#worldMapTree .map-fold-here')?.closest('.map-region, .map-world')?.scrollIntoView({ behavior: 'smooth', block: 'center' }));
}

async function loadLichLuyen() {
    if (!token) return;
    try {
        __mapData = await api('/api/lich-luyen');
        let current = 'Chưa xác định';
        for (const w of __mapData.the_gioi) {
            for (const m of (w.ban_do || [])) if (m.dang_o_day) current = `${w.ten} → ${m.ten}`;
            for (const k of (w.khu_vuc || [])) for (const m of (k.ban_do || [])) if (m.dang_o_day) current = `${w.ten} → ${k.ten} → ${m.ten}`;
        }
        const cm = $('currentMap');
        if (cm) { cm.innerHTML = `📍 Vị trí hiện tại: <b>${esc(current)}</b> · Cảnh giới hiện tại: ${esc(__mapData.canh_gioi_hien_tai)}`; cm.removeAttribute('aria-busy'); cm.classList.remove('tt-loading'); }
        renderMapTree();
        if (__mapData.truyen_tong) showTeleport(__mapData.truyen_tong);
        bfLoadParty();
    } catch (e) {
        if ($('worldMapTree')) $('worldMapTree').textContent = e.message;
    }
}

async function showMap(id, noScroll = false) {
    try {
        await bfLoadArt();
        __openMapId = Number(id);
        rememberOpenMap(__openMapId);
        const r = await api('/api/lich-luyen/map/' + id);
        const m = r.map, ct = r.chien_truong;
        const realm = Number(__mapData?.canh_gioi_hien_tai || 0);
        const eligible = realm >= m.canh_gioi_thap_nhat && (!m.canh_gioi_cao_nhat || realm <= m.canh_gioi_cao_nhat);
        const safe = Number(m.loai_map) === 0;
        const moving = !!r.truyen_tong;
        let action;
        if (r.dang_o_day) action = safe ? '<button class="gold" disabled>📍 Đang ở bản đồ này</button>'
            : `<button class="gold" disabled>📍 Đang ở bản đồ này</button><button class="red" onclick="openPage('battlefield')">${ICON_SWORD} Vào Chiến Trường</button>`;
        else action = `<button class="blue" ${eligible && !moving ? '' : 'disabled'} onclick="moveMap(${m.id})">🌀 Truyền Tống</button>${eligible ? '' : '<span class="muted">Cảnh giới chưa phù hợp.</span>'}`;
        let body;
        if (safe) {
            body = `<h4>${ICON_CITY} Khu vực an toàn</h4><p class="muted">Không thể chiến đấu với yêu thú tại đây. Cửa hàng chỉ sử dụng được khi bạn đang đứng ở map an toàn.</p>`;
        } else if (ct) {
            const kinds = (ct.loai_quai || []).map(q => {
                const t = Number(q.type || 0), tn = t === 2 ? 'Thủ Lĩnh' : t === 1 ? 'Tinh Anh' : 'Quái thường', ic = t === 2 ? '👹' : t === 1 ? '🐯' : '🐺';
                return `<div class="item bf-kind bf-kind-${t}"><div class="icon bf-kind-art">${bfMonsterImg(q.ten) || ic}</div><h4>${esc(q.ten)}</h4><p>${tn} · Cảnh giới ${q.canh_gioi} tầng ${q.tang || 1}<br>HP ${bfNum(q.hp)} · ATK ${bfNum(q.atk)} · DEF ${bfNum(q.def)} · SPD ${bfNum(q.toc_do)}</p><footer><span>${Number(q.dang_xuat_hien || 0) ? `Đang xuất hiện: ${q.dang_xuat_hien}` : 'Chưa xuất hiện'}</span></footer></div>`;
            }).join('');
            body = `<div class="bf-summary">
                <div><b>${ct.so_quai}/${ct.tong_o}</b><span>yêu thú hiện diện</span></div>
                <div><b>${ct.dang_giao_chien}</b><span>đang giao chiến</span></div>
                <div><b>${ct.nguoi_choi}</b><span>đạo hữu trên map</span></div>
                <div><b>${ct.co_thu_linh ? '👹 Có' : 'Không'}</b><span>Thủ Lĩnh</span></div>
            </div>
            <p class="muted">Tối đa ${ct.tong_o} yêu thú cùng lúc, mỗi vị trí hồi sinh sau ${Number(r.respawn_seconds || 60)} giây, chỉ 1 Thủ Lĩnh tồn tại cùng lúc. Yêu thú bị thương giữ nguyên HP và chỉ hồi 10%/giây sau 60 giây không bị tấn công.</p>
            <h4>Các loại yêu thú</h4><div class="item-grid">${kinds || '<p class="muted">Bản đồ này chưa được gắn quái trong DB.</p>'}</div>`;
        } else body = '<p class="muted">Bản đồ này chưa được gắn quái trong DB.</p>';
        $('mapDetail').innerHTML = `<h3>${esc(m.ten)}</h3><p>${esc(m.mo_ta || '')}</p><p><b>Thế giới:</b> ${esc(m.the_gioi_ten)}${m.khu_vuc_ten ? ' · <b>Khu vực:</b> ' + esc(m.khu_vuc_ten) : ''}<br><b>Giới hạn:</b> ${realmRange(m)}<br><b>Loại map:</b> ${safe ? ICON_CITY + ' Map an toàn' : ICON_SWORD + ' Map chiến đấu — Chiến Trường nhiều người'}</p><div class="actions">${action}</div>${body}`;
        if (!noScroll) requestAnimationFrame(() => $('mapDetail').scrollIntoView({ behavior: 'smooth', block: 'start' }));
    } catch (e) {
        toast(e.message, true);
    }
}

// ---------- 2. Truyền Tống ----------
let __tpData = null, __tpTimer = null, __tpFinishing = false;
function showTeleport(tp) {
    if (!tp) return;
    __tpData = { ...tp, localEnd: Date.now() + Math.max(0, Number(tp.con_lai || 0)) * 1000, total: Math.max(1, Number(tp.tong_giay || 1)) };
    $('ttTeleportDest').textContent = `Trận pháp đang đưa bạn tới ${tp.den_ten || 'bản đồ mới'}...`;
    $('ttTeleport').classList.remove('hidden');
    document.body.classList.add('tt-teleporting');
    bfLeave();
    clearInterval(__tpTimer);
    const tick = () => {
        if (!__tpData) return;
        const left = Math.max(0, __tpData.localEnd - Date.now());
        const pct = Math.min(100, 100 - (left / (__tpData.total * 1000)) * 100);
        $('ttTeleportFill').style.width = pct.toFixed(1) + '%';
        $('ttTeleport').querySelector('.tt-teleport-bar')?.setAttribute('aria-valuenow', String(Math.round(pct)));
        $('ttTeleportLeft').textContent = left > 0 ? `${Math.ceil(left / 1000)} giây` : 'Đang hạ xuống...';
        if (left <= 0) finishTeleport();
    };
    tick();
    __tpTimer = setInterval(tick, 100);
}
function hideTeleport() {
    clearInterval(__tpTimer); __tpTimer = null; __tpData = null;
    $('ttTeleport')?.classList.add('hidden');
    document.body.classList.remove('tt-teleporting');
}
async function finishTeleport() {
    if (__tpFinishing || !__tpData) return;
    __tpFinishing = true;
    try {
        const r = await api('/api/di-chuyen/hoan-tat', { method: 'POST' });
        hideTeleport();
        player = r.player; renderPlayer();
        toast('🌀 ' + r.message);
        await loadLichLuyen();
        if ($('page-fight')?.classList.contains('active')) await showMap(r.ban_do_id, true);
        if ($('page-battlefield')?.classList.contains('active')) {
            if (Number(r.den_loai_map) === 1) bfOnShow(); else openPage('fight');
        }
    } catch (e) {
        const m = /còn (\d+) giây/.exec(e.message || '');
        if (m && __tpData) { __tpData.localEnd = Date.now() + Number(m[1]) * 1000; }
        else { hideTeleport(); toast(e.message, true); }
    } finally { __tpFinishing = false; }
}
async function cancelTeleport() {
    try { const r = await api('/api/di-chuyen/huy', { method: 'POST' }); toast(r.message); } catch (e) { toast(e.message, true); }
    hideTeleport();
    if ($('page-battlefield')?.classList.contains('active')) bfOnShow();
}
async function checkTeleportState() {
    if (!token) return;
    try { const r = await api('/api/di-chuyen/trang-thai'); if (r.truyen_tong) showTeleport(r.truyen_tong); } catch (e) { }
}
async function moveMap(id) {
    try {
        const r = await api('/api/di-chuyen', { method: 'POST', body: JSON.stringify({ ban_do_id: id }) });
        if (r.teleporting) showTeleport(r.truyen_tong); else toast(r.message);
    } catch (e) { toast(e.message, true); }
}

// ---------- 3. Chiến Trường ----------
// V105: toàn bộ đồ họa Chiến Trường là pixel art sinh bởi tools/gen_pixel_assets.py.
const BF_PX = 2;                       // 1 pixel nghệ thuật = 2 đơn vị bản đồ
const BF_ART_VER = 'v106';
const BF = {
    active: false, ok: false, map: null,
    cfg: { w: 1600, h: 1000, spawn: [800, 500], attack_range: 170, move_speed: 240, safe_radius: 170, party_max: 3, respawn_seconds: 60, regen_delay: 60, aggro_radius: 70, wander_speed: 55 },
    me: { x: 800, y: 500, dir: 1, moving: false }, players: new Map(), monsters: [], mr: new Map(), party: null, invites: [], skew: 0,
    sel: null, moveTo: null, pending: null, keys: new Set(), raf: 0, lastFrame: 0, lastSent: 0, sentX: 0, sentY: 0, moved: false,
    canvas: null, ctx: null, dpr: 1, cssW: 0, cssH: 0, scale: 1, cam: { x: 0, y: 0 }, deco: [], ground: null, theme: 'co',
    pollTimer: 0, uiTimer: 0, httpPosBusy: false, busyAction: false, ro: null
};
let __bfBattle = null;

function bfWsSend(obj) {
    if (!realtimeConnected()) return false;
    try { __rtSocket.send(JSON.stringify(obj)); return true; } catch (e) { return false; }
}
function bfServerNow() { return (Date.now() + BF.skew) / 1000; }
function bfDist(a, b) { return Math.hypot(a.x - b.x, a.y - b.y); }
function bfMonster(slot) { return BF.monsters.find(m => Number(m.slot) === Number(slot)); }
function bfMyId() { return Number(player?.user_id || 0); }
function bfInMyParty(uid) { return !!BF.party?.members?.some(m => Number(m.user_id) === Number(uid)); }
function bfIsLeader() { return !BF.party || Number(BF.party.leader_id) === bfMyId(); }
function bfMulberry(seed) { return () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

// ---------- tài nguyên pixel ----------
const BF_ART = { ready: false, loading: null, atlas: null, img: {}, thumbs: new Map(), looks: new Map() };
function bfLoadArt() {
    if (BF_ART.ready) return Promise.resolve(true);
    if (BF_ART.loading) return BF_ART.loading;
    const base = '/static/assets/pixel/';
    const loadImg = src => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = base + src + '?' + BF_ART_VER; });
    BF_ART.loading = fetch(base + 'atlas.json?' + BF_ART_VER).then(r => r.json()).then(async atlas => {
        BF_ART.atlas = atlas;
        const [mon, decor, h0, h1] = await Promise.all([loadImg(atlas.monster.file), loadImg(atlas.decor.file), loadImg(atlas.hero['0'].file), loadImg(atlas.hero['1'].file)]);
        Object.assign(BF_ART.img, { mon, decor, hero0: h0, hero1: h1 });
        BF_ART.ready = true;
        if (BF.map) BF.ground = null;      // dựng lại nền khi có đủ ảnh trang trí
        return true;
    }).catch(() => { BF_ART.loading = null; return false; });
    return BF_ART.loading;
}

// Suy ra loài + hệ từ tên quái (bỏ tiền tố cấp bậc và hậu tố tên bản đồ).
const BF_RANK_PREFIX = /^(Huyết Mạch|Cổ Chủng|Vương Huyết|Thái Cổ|Dị Huyết|Biến Dị|Hoang Cổ Thủ Lĩnh|Thánh Thú|Yêu Vương|Cổ Thú Vương|Thú Vương|Ma Thú Chúa)\s+/;
const BF_SPECIES_WORDS = { 'Lang': 'wolf', 'Hồ': 'fox', 'Hổ': 'tiger', 'Báo': 'leopard', 'Sư': 'lion', 'Miêu': 'cat', 'Hùng': 'bear', 'Tê': 'rhino', 'Thố': 'rabbit', 'Viên': 'ape',
    'Long': 'dragon', 'Giao': 'jiao', 'Xà': 'snake', 'Mãng': 'snake', 'Chu': 'spider', 'Hạt': 'scorpion', 'Điệp': 'butterfly', 'Trùng': 'bug', 'Quy': 'turtle', 'Tích': 'lizard',
    'Khôi': 'golem', 'Lỗi': 'golem', 'Kình': 'fish', 'Ngư': 'fish', 'Ưng': 'bird', 'Điêu': 'bird', 'Điểu': 'bird', 'Hạc': 'bird', 'Bằng': 'bird', 'Phượng': 'bird', 'Loan': 'bird', 'Ô': 'bird' };
const BF_ELEMENT_WORDS = [['hoa', ['Hỏa', 'Viêm', 'Xích', 'Diễm', 'Liệt']], ['bang', ['Băng', 'Hàn']], ['loi', ['Lôi', 'Điện']], ['huyet', ['Huyết', 'Nha']],
    ['ma', ['Ma', 'Hắc', 'U', 'Minh', 'Ám', 'Phệ']], ['kim', ['Kim', 'Dương']], ['moc', ['Thanh', 'Mộc', 'Bích', 'Lục']], ['thanh', ['Bạch', 'Thánh', 'Ngân', 'Nguyệt', 'Tiên', 'Âm']],
    ['thach', ['Thạch', 'Thiết', 'Giáp']], ['phong', ['Phong', 'Ảnh']], ['hu', ['Hư', 'Tinh', 'Hỗn', 'Không', 'Côn']], ['linh', ['Linh', 'Huyền']]];
function bfMonsterLook(name) {
    const key = String(name || '');
    if (BF_ART.looks.has(key)) return BF_ART.looks.get(key);
    let segs = key.split('·').map(s => s.trim()).filter(Boolean);
    if (segs.length > 1 && /\d\s*$/.test(segs[segs.length - 1])) segs.pop();
    let species = 'beast', seg = segs[0] || key;
    for (const s of segs) {
        const words = s.replace(BF_RANK_PREFIX, '').split(/\s+/);
        const hit = [...words].reverse().find(w => BF_SPECIES_WORDS[w]);
        if (hit) { species = BF_SPECIES_WORDS[hit]; seg = s; break; }
    }
    const words = seg.replace(BF_RANK_PREFIX, '').split(/\s+/);
    let element = 'tu_nhien';
    for (const [el, list] of BF_ELEMENT_WORDS) if (words.some(w => list.includes(w))) { element = el; break; }
    const look = { species, element };
    BF_ART.looks.set(key, look);
    return look;
}
function bfMonsterCell(name, frame) {
    const a = BF_ART.atlas?.monster; if (!a) return null;
    const look = bfMonsterLook(name);
    const si = Math.max(0, a.species.indexOf(look.species)), ei = Math.max(0, a.elements.indexOf(look.element));
    return { sx: (si * a.frames + (frame % a.frames)) * a.w, sy: ei * a.h, w: a.w, h: a.h };
}
function bfMonsterThumb(name, scale = 3) {
    const key = name + '|' + scale;
    if (BF_ART.thumbs.has(key)) return BF_ART.thumbs.get(key);
    if (!BF_ART.ready) return '';
    const c = bfMonsterCell(name, 0), cv = document.createElement('canvas');
    cv.width = c.w * scale; cv.height = c.h * scale;
    const x = cv.getContext('2d'); x.imageSmoothingEnabled = false;
    x.drawImage(BF_ART.img.mon, c.sx, c.sy, c.w, c.h, 0, 0, cv.width, cv.height);
    const url = cv.toDataURL();
    BF_ART.thumbs.set(key, url);
    return url;
}
function bfMonsterImg(name, cls = 'bf-pixel-thumb') {
    const src = bfMonsterThumb(name);
    return src ? `<img class="${cls}" src="${src}" alt="" width="72" height="56">` : '';
}

// ---------- nền pixel theo chủ đề bản đồ ----------
function bfThemeFor(map) {
    const s = `${map?.ten || ''} ${map?.khu_vuc_ten || ''}`;
    if (/Băng|Tuyết|Hàn/.test(s)) return 'tuyet';
    if (/Sa Mạc|Sa Địa|Sa Ma|Hoang Nguyên|Lưu Viêm|Đại Sa/.test(s)) return 'sa';
    if (/Đầm Lầy|Hải|Trì|Thủy|Hà Cốc/.test(s)) return 'dam';
    if (/Tinh Không|Hư Không|Loạn Lưu|Vẫn Thạch|Tinh Hải|Tinh Vực|Hư Vương|Liệt Phùng|Bản Nguyên|Tinh Giới|Tinh Mộ|Toái Tinh/.test(s)) return 'hu';
    if (/Ma|Huyết|Cốt|Thi Địa|Tà Địa|U Ám|Dị Địa|Chiến Trường|Ảnh Sát/.test(s)) return 'ma';
    return 'co';
}
const BF_DECOR_SET = {
    co: { big: { tree: 5, pine: 2, bush: 3, rock: 2, stump: 1 }, small: { tuft: 6, flowers: 3, pebble: 2, mushroom: 1 } },
    tuyet: { big: { pine: 6, rock: 3, deadtree: 1, crystal: 1, bush: 1 }, small: { tuft: 3, pebble: 3, flowers: 1 } },
    sa: { big: { cactus: 4, rock: 3, deadtree: 2, bones: 2 }, small: { tuft: 4, pebble: 4 } },
    ma: { big: { deadtree: 4, rock: 2, crystal: 2, bones: 2, tree: 1 }, small: { mushroom: 3, tuft: 2, pebble: 2, flowers: 1 } },
    hu: { big: { crystal: 5, rock: 3, pine: 1 }, small: { flowers: 3, pebble: 2, tuft: 1 } },
    dam: { big: { tree: 3, reeds: 4, bush: 2, rock: 1, stump: 1 }, small: { mushroom: 2, tuft: 5, flowers: 1 } },
};
function bfPick(rnd, weights) {
    const tot = Object.values(weights).reduce((a, b) => a + b, 0);
    let r = rnd() * tot;
    for (const [k, w] of Object.entries(weights)) { if ((r -= w) < 0) return k; }
    return Object.keys(weights)[0];
}
function bfHex(h) { const n = parseInt(String(h).slice(1), 16); return [n >> 16 & 255, n >> 8 & 255, n & 255]; }
function bfBuildWorld(map) {
    const theme = bfThemeFor(map), T = BF_ART.atlas?.themes?.[theme];
    const { w, h, spawn, safe_radius } = BF.cfg;
    const GW = Math.ceil(w / BF_PX), GH = Math.ceil(h / BF_PX);
    const cv = document.createElement('canvas'); cv.width = GW; cv.height = GH;
    const ctx = cv.getContext('2d');
    const seed = Number(map.id || 1) * 7919;
    const rnd = bfMulberry(seed);
    const G = (T?.ground || ['#2f5a36', '#356640', '#3d7047', '#2a5030']).map(bfHex);
    const SP = (T?.speck || ['#5d8f4f', '#7aa95c', '#244628']).map(bfHex);
    const PA = (T?.path || ['#7a6446', '#8c7552']).map(bfHex), ED = bfHex(T?.edge || '#4a5a33');
    // Nhiễu giá trị có hạt giống: nền loang tự nhiên nhưng cố định theo bản đồ.
    const hash = (x, y, s) => { let n = Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(s, 2147483647); n = Math.imul(n ^ (n >>> 13), 1274126177); return ((n ^ (n >>> 16)) >>> 0) / 4294967296; };
    const noise = (x, y, sc, s) => {
        const gx = x / sc, gy = y / sc, x0 = Math.floor(gx), y0 = Math.floor(gy), fx = gx - x0, fy = gy - y0;
        const ux = fx * fx * (3 - 2 * fx), uy = fy * fy * (3 - 2 * fy);
        const a = hash(x0, y0, s), b = hash(x0 + 1, y0, s), c = hash(x0, y0 + 1, s), d = hash(x0 + 1, y0 + 1, s);
        return a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy;
    };
    const img = ctx.createImageData(GW, GH), px = img.data;
    const cx = spawn[0] / BF_PX, cy = spawn[1] / BF_PX, R = safe_radius / BF_PX;
    const pathAt = (x, y) => noise(x, y, 46, seed + 7) * 0.75 + noise(x, y, 13, seed + 9) * 0.25;
    for (let y = 0; y < GH; y++) {
        for (let x = 0; x < GW; x++) {
            const i = (y * GW + x) * 4;
            let c;
            const d = Math.hypot(x - cx, y - cy);
            if (d < R - 3) {
                // Quảng trường đá + trận pháp truyền tống ở giữa bản đồ.
                const bx = Math.floor((x - cx + 300) / 7), by = Math.floor((y - cy + 300) / 5);
                const grout = (x - cx + 300) % 7 === 0 || (y - cy + 300) % 5 === 0;
                c = grout ? [74, 70, 63] : ((bx + by) % 2 ? [112, 106, 96] : [124, 117, 106]);
                if (hash(x, y, seed + 3) < 0.05) c = [100, 95, 86];
                const ring = Math.abs(d - R * 0.74), ring2 = Math.abs(d - R * 0.42), ang = Math.atan2(y - cy, x - cx);
                if (ring < 1.1 && (Math.floor((ang + Math.PI) * 9) % 3) !== 0) c = [143, 227, 200];
                else if (ring2 < 0.9) c = [232, 202, 142];
                else if (d < 3.2) c = [232, 202, 142];
            } else if (d < R) {
                c = [70, 66, 60];
            } else {
                const n = noise(x, y, 38, seed) * 0.62 + noise(x, y, 9, seed + 1) * 0.38;
                c = G[n < 0.34 ? 3 : n < 0.5 ? 0 : n < 0.66 ? 1 : 2];
                const p = pathAt(x, y);
                if (p > 0.665) c = PA[(noise(x, y, 5, seed + 4) > 0.55) ? 1 : 0];
                else if (p > 0.645) c = ED;
                const r = hash(x, y, seed + 5);
                if (p <= 0.645) {
                    if (r < 0.010) c = SP[0];
                    else if (r < 0.016) c = SP[2];
                    else if (r > 0.992 && y > 0) {   // ngọn cỏ 2 pixel
                        c = SP[1];
                        const j = ((y - 1) * GW + x) * 4; px[j] = SP[0][0]; px[j + 1] = SP[0][1]; px[j + 2] = SP[0][2];
                    }
                } else if (r < 0.03) c = PA[1].map(v => Math.min(255, v + 14));
            }
            px[i] = c[0]; px[i + 1] = c[1]; px[i + 2] = c[2]; px[i + 3] = 255;
        }
    }
    ctx.putImageData(img, 0, 0);
    // Trang trí nhỏ vẽ thẳng vào nền; trang trí lớn giữ làm thực thể để xếp chiều sâu với nhân vật.
    const deco = [];
    const D = BF_ART.atlas?.decor, set = BF_DECOR_SET[theme] || BF_DECOR_SET.co;
    if (D && BF_ART.img.decor) {
        const ti = Math.max(0, D.themes.indexOf(theme));
        const far = (x, y, pad) => Math.hypot(x - spawn[0], y - spawn[1]) > safe_radius + pad;
        for (let i = 0; i < 230; i++) {
            const x = 20 + rnd() * (w - 40), y = 30 + rnd() * (h - 40);
            if (!far(x, y, 20) || pathAt(x / BF_PX, y / BF_PX) > 0.645) continue;
            const k = D.kinds.indexOf(bfPick(rnd, set.small));
            ctx.drawImage(BF_ART.img.decor, k * D.w, ti * D.h, D.w, D.h, Math.round(x / BF_PX - D.w / 2), Math.round(y / BF_PX - D.h + 2), D.w, D.h);
        }
        for (let i = 0; i < 70 && deco.length < 46; i++) {
            const x = 30 + rnd() * (w - 60), y = 60 + rnd() * (h - 70);
            if (!far(x, y, 60) || pathAt(x / BF_PX, y / BF_PX) > 0.64) continue;
            if (deco.some(o => Math.hypot(o.x - x, o.y - y) < 70)) continue;
            deco.push({ x, y, k: D.kinds.indexOf(bfPick(rnd, set.big)), ti, flip: rnd() < 0.5 });
        }
    }
    BF.theme = theme;
    BF.deco = deco;
    BF.ground = cv;
}

function bfResize() {
    const wrap = $('bfStageWrap'), cv = $('bfCanvas');
    if (!wrap || !cv) return;
    const w = Math.max(260, wrap.clientWidth);
    const mobile = w < 640;
    const h = Math.round(Math.max(300, Math.min(window.innerHeight * (mobile ? 0.62 : 0.68), w * (mobile ? 1.12 : 0.58))));
    // V108: tối đa 2x; pixel art không nét hơn ở 3x nhưng tốn gấp ~2,25 lần công vẽ.
    // Máy yếu (đo được khung hình chậm) thì hạ hẳn về 1x.
    BF.dpr = Math.min(BF.lowPower ? 1 : 2, window.devicePixelRatio || 1);
    BF.frameGap = (mobile || window.matchMedia?.('(pointer: coarse)').matches) ? 32 : 15;
    BF.idleDrawn = false;  // đổi kích thước canvas sẽ xóa hình, cần vẽ lại nền chờ
    BF.miniBg = null; BF_LABELS.clear();
    BF.cssW = w; BF.cssH = h;
    cv.style.height = h + 'px';
    cv.width = Math.round(w * BF.dpr); cv.height = Math.round(h * BF.dpr);
    // Khóa tỉ lệ để mỗi pixel nghệ thuật là số nguyên pixel màn hình -> hình sắc nét.
    const s0 = w / (mobile ? 620 : 1060);
    // Ưu tiên làm tròn lên: màn hình DPR lẻ (1,25 / 1,5) không bị thu nhỏ quá mức.
    const dev = Math.max(1, Math.round(BF_PX * s0 * BF.dpr + 0.3));
    BF.scale = dev / (BF_PX * BF.dpr);
    BF.ctx = cv.getContext('2d');
    BF.ctx.imageSmoothingEnabled = false;
}

// Lớp phủ "Đang tải Chiến Trường" trong lúc tải hình ảnh và dữ liệu bản đồ.
function bfShowLoading(on, step = '') {
    const el = $('bfLoading'); if (!el) return;
    el.classList.toggle('hidden', !on);
    const s = $('bfLoadingStep'); if (s) s.textContent = step;
}
async function bfOnShow() {
    BF.active = true;
    if (!BF.canvas) bfBindCanvas();
    bfResize();
    let done = 0;
    const tick = p => p.finally(() => { done += 1; bfShowLoading(done < 2, `Đã tải ${done}/2: hình ảnh và bản đồ`); });
    bfShowLoading(true, 'Đang tải hình ảnh và bản đồ (0/2)');
    try { await Promise.all([tick(bfLoadArt()), tick(bfReload(true))]); }
    finally { bfShowLoading(false); }
    if (!BF.raf) BF.raf = requestAnimationFrame(bfFrame);
    clearInterval(BF.uiTimer);
    BF.uiTimer = setInterval(() => { if (BF.active) { bfRenderTarget(); bfRenderStatus(); } }, 300);
    clearInterval(BF.pollTimer);
    BF.pollTimer = setInterval(() => { if (BF.active && !document.hidden && !realtimeConnected()) bfReload(false); }, 1500);
}
function bfOnHide() {
    if (!BF.active) return;
    BF.active = false;
    BF.keys.clear(); BF.moveTo = null; BF.pending = null;
    clearInterval(BF.uiTimer); clearInterval(BF.pollTimer);
    if (BF.raf) cancelAnimationFrame(BF.raf);
    BF.raf = 0;
    bfLeave();
}
function bfLeave() { bfWsSend({ type: 'bf_leave' }); }

async function bfReload(first = false) {
    try {
        const r = await api('/api/chien-truong');
        BF.cfg = { ...BF.cfg, ...(r.config || {}) };
        BF.skew = Number(r.now || 0) * 1000 - Date.now();
        bfSetParty(r);
        if (!r.ok) {
            BF.ok = false; BF.map = null; BF.monsters = []; BF.mr.clear(); BF.players.clear();
            $('bfMapName').textContent = '';
            const empty = $('bfEmpty');
            empty.innerHTML = `<div><b>${r.truyen_tong ? '🌀 Đang truyền tống...' : '🏯 Bạn đang ở khu vực an toàn'}</b><p>${esc(r.message || '')}</p><button class="blue" onclick="openPage('fight')">Mở Lịch Luyện</button></div>`;
            empty.classList.remove('hidden');
            bfRenderTarget(); bfRenderStatus();
            return;
        }
        $('bfEmpty').classList.add('hidden');
        const changed = !BF.map || Number(BF.map.id) !== Number(r.map.id);
        BF.ok = true; BF.map = r.map;
        if (changed || first) {
            BF.me.x = Number(r.me.x); BF.me.y = Number(r.me.y);
            BF.ground = null; BF.mr.clear();
            BF.sel = null; BF.moveTo = null; BF.pending = null;
            BF.sentX = BF.me.x; BF.sentY = BF.me.y;
        }
        $('bfMapName').textContent = `${r.map.the_gioi_ten}${r.map.khu_vuc_ten ? ' · ' + r.map.khu_vuc_ten : ''} · ${r.map.ten}`;
        bfApplyPlayers(r.players || []);
        bfApplyMonsters(r.monsters || [], r.now);
        if (first || changed) bfWsSend({ type: 'bf_join' });
        bfRenderTarget(); bfRenderStatus();
        // V108: server đang giữ một trận của mình mà màn hình chưa mở (lỡ tin bf_aggro) thì mở lại.
        if (r.battle_active && !__combatLocked) loadCombatState();
    } catch (e) {
        if (first) toast(e.message, true);
    }
}
function bfApplyPlayers(list) {
    const me = bfMyId(), seen = new Set();
    for (const p of list) {
        const id = Number(p.id);
        seen.add(id);
        if (id === me) { const prev = BF.meInfo?.busy; BF.meInfo = p; if (p.busy === 'pvp' && prev !== 'pvp') pollPvp(); continue; }
        const cur = BF.players.get(id);
        if (cur) { Object.assign(cur, p, { x: cur.x, y: cur.y }); if (Math.abs(Number(p.x) - cur.tx) > 0.5) cur.dir = Number(p.x) < cur.tx ? -1 : 1; cur.tx = Number(p.x); cur.ty = Number(p.y); }
        else BF.players.set(id, { ...p, x: Number(p.x), y: Number(p.y), tx: Number(p.x), ty: Number(p.y), dir: 1 });
    }
    for (const id of [...BF.players.keys()]) if (!seen.has(id)) BF.players.delete(id);
    if (BF.sel?.kind === 'p' && !BF.players.has(Number(BF.sel.id))) BF.sel = null;
}
function bfApplyMonsters(list, now) {
    if (now) BF.skew = Number(now) * 1000 - Date.now();
    // Giữ vị trí đang vẽ để quái đi mượt giữa các lần server gửi (1 giây/lần).
    const seen = new Set();
    for (const m of (list || [])) {
        if (!m.alive) continue;
        seen.add(m.slot);
        let r = BF.mr.get(m.slot);
        const sx = Number(m.x), sy = Number(m.y);
        if (!r || r.id !== m.id || Math.hypot(r.x - sx, r.y - sy) > 160) { r = { id: m.id, x: sx, y: sy, dir: 1, moving: false }; BF.mr.set(m.slot, r); }
        r.sx = sx; r.sy = sy; r.tx = Number(m.tx ?? sx); r.ty = Number(m.ty ?? sy); r.spd = Number(m.spd || BF.cfg.wander_speed || 55); r.busy = !!m.busy;
        m.x = r.x; m.y = r.y;
    }
    for (const k of [...BF.mr.keys()]) if (!seen.has(k)) BF.mr.delete(k);
    BF.monsters = list || [];
    if (BF.sel?.kind === 'm') {
        const m = bfMonster(BF.sel.slot);
        if (!m || !m.alive) { BF.sel = null; BF.pending = null; }
    }
}

// --- vòng lặp khung hình ---
function bfFrame(t) {
    if (!BF.active) { BF.raf = 0; return; }
    BF.raf = requestAnimationFrame(bfFrame);
    // Tab ẩn: không vẽ gì cả.
    if (document.hidden) return;
    // Khu an toàn/đang truyền tống (chưa có bản đồ): nền tĩnh, vẽ một lần là đủ.
    if (!BF.ok) {
        if (!BF.idleDrawn) { bfDrawIdle(); BF.idleDrawn = true; }
        return;
    }
    BF.idleDrawn = false;
    // V108: màn 120–144 Hz không cần vẽ quá ~60 khung/giây; khi bảng trận che bản đồ thì ~8 khung/giây là đủ.
    // V110: điện thoại ~30 khung/giây (BF.frameGap): pixel art vẫn mượt, công vẽ và nhiệt giảm một nửa.
    const gap = __combatLocked ? 120 : (BF.frameGap || 15);
    if (BF.lastFrame && t - BF.lastFrame < gap) return;
    const dt = Math.min(0.05, Math.max(0, (t - (BF.lastFrame || t)) / 1000));
    BF.lastFrame = t;
    bfStep(dt, t);
    const t0 = performance.now();
    bfDraw(t);
    bfWatchFrame(performance.now() - t0);
}
// V108: đo thời gian vẽ; trung bình > 12 ms trong 120 khung (~2 giây) thì giảm mật độ điểm ảnh một lần.
function bfWatchFrame(ms) {
    if (BF.lowPower || __combatLocked) return;
    BF.perfSum = (BF.perfSum || 0) + ms; BF.perfN = (BF.perfN || 0) + 1;
    if (BF.perfN < 120) return;
    const avg = BF.perfSum / BF.perfN;
    BF.perfSum = 0; BF.perfN = 0;
    if (avg > 12 && (window.devicePixelRatio || 1) > 1) { BF.lowPower = true; bfResize(); }
}
function bfCanMove() {
    return BF.ok && !__combatLocked && !document.body.classList.contains('tt-teleporting') && $('pvpBattleModal')?.classList.contains('hidden') !== false;
}
function bfStep(dt, t) {
    const me = BF.me, speed = Number(BF.cfg.move_speed || 240);
    let vx = 0, vy = 0;
    if (bfCanMove()) {
        const k = BF.keys;
        if (k.has('a') || k.has('arrowleft')) vx -= 1;
        if (k.has('d') || k.has('arrowright')) vx += 1;
        if (k.has('w') || k.has('arrowup')) vy -= 1;
        if (k.has('s') || k.has('arrowdown')) vy += 1;
        if (vx || vy) { BF.moveTo = null; BF.pending = null; const n = Math.hypot(vx, vy); vx /= n; vy /= n; }
        else if (BF.moveTo) {
            const dx = BF.moveTo.x - me.x, dy = BF.moveTo.y - me.y, d = Math.hypot(dx, dy);
            if (d < 3) BF.moveTo = null; else { vx = dx / d; vy = dy / d; if (d < speed * dt) { vx *= d / (speed * dt); vy *= d / (speed * dt); } }
        }
    } else { BF.moveTo = null; }
    me.moving = !!(vx || vy);
    if (me.moving) {
        me.x = Math.min(BF.cfg.w - 20, Math.max(20, me.x + vx * speed * dt));
        me.y = Math.min(BF.cfg.h - 20, Math.max(20, me.y + vy * speed * dt));
        if (Math.abs(vx) > 0.05) me.dir = vx < 0 ? -1 : 1;
        BF.moved = true;
    }
    // Quái: đi về đích server chọn, tự hiệu chỉnh nếu lệch xa vị trí server.
    for (const m of BF.monsters) {
        const r = BF.mr.get(m.slot);
        if (!r) continue;
        const goal = r.busy ? { x: r.sx, y: r.sy } : { x: r.tx, y: r.ty };
        if (Math.hypot(r.x - r.sx, r.y - r.sy) > 70) { r.x += (r.sx - r.x) * Math.min(1, dt * 3); r.y += (r.sy - r.y) * Math.min(1, dt * 3); }
        const dx = goal.x - r.x, dy = goal.y - r.y, d = Math.hypot(dx, dy);
        const v = (r.busy ? 160 : r.spd) * dt;
        r.moving = d > 0.8;
        if (r.moving) {
            const s = Math.min(1, v / d);
            r.x += dx * s; r.y += dy * s;
            if (Math.abs(dx) > 0.3) r.dir = dx < 0 ? -1 : 1;
        }
        // V108: đang giao chiến hoặc có người chơi áp sát vùng phát hiện thì quay mặt về phía người đó.
        const foe = bfNearestPlayer(r);
        if (foe && (r.busy || foe.d < BF.cfg.aggro_radius * 1.6) && Math.abs(foe.x - r.x) > 2) r.dir = foe.x < r.x ? -1 : 1;
        m.x = r.x; m.y = r.y;
    }
    // Đã tới gần mục tiêu đang chờ -> tự ra tay.
    if (BF.pending && !BF.busyAction) {
        const tgt = BF.pending.kind === 'm' ? bfMonster(BF.pending.slot) : BF.players.get(Number(BF.pending.id));
        if (!tgt || (BF.pending.kind === 'm' && (!tgt.alive || tgt.busy))) BF.pending = null;
        else if (bfDist(me, tgt) <= BF.cfg.attack_range - 4) {
            const p = BF.pending; BF.pending = null; BF.moveTo = null;
            if (p.kind === 'm') bfAttack(p.slot); else bfChallenge(p.id, true);
        }
    }
    // Gửi vị trí: WebSocket ~11 lần/giây, HTTP dự phòng ~3 lần/giây.
    const moved = Math.abs(me.x - BF.sentX) > 0.5 || Math.abs(me.y - BF.sentY) > 0.5;
    if (moved) {
        const ws = realtimeConnected();
        if (t - BF.lastSent > (ws ? 90 : 350)) {
            BF.lastSent = t; BF.sentX = me.x; BF.sentY = me.y;
            const x = Math.round(me.x * 10) / 10, y = Math.round(me.y * 10) / 10;
            if (!bfWsSend({ type: 'bf_pos', x, y }) && !BF.httpPosBusy) {
                BF.httpPosBusy = true;
                api('/api/chien-truong/vi-tri', { method: 'POST', body: JSON.stringify({ x, y }) })
                    .then(r => { if (r.corrected) { me.x = r.x; me.y = r.y; BF.sentX = r.x; BF.sentY = r.y; } if (r.aggro) loadCombatState(); })
                    .catch(() => { }).finally(() => { BF.httpPosBusy = false; });
            }
        }
    }
    for (const p of BF.players.values()) {
        const k = Math.min(1, dt * 10);
        p.x += (p.tx - p.x) * k; p.y += (p.ty - p.y) * k;
        p.moving = Math.hypot(p.tx - p.x, p.ty - p.y) > 1.5;
    }
    const viewW = BF.cssW / BF.scale, viewH = BF.cssH / BF.scale, snap = BF.scale * BF.dpr;
    const camX = viewW >= BF.cfg.w ? (BF.cfg.w - viewW) / 2 : Math.min(BF.cfg.w - viewW, Math.max(0, me.x - viewW / 2));
    const camY = viewH >= BF.cfg.h ? (BF.cfg.h - viewH) / 2 : Math.min(BF.cfg.h - viewH, Math.max(0, me.y - viewH / 2));
    BF.cam.x = Math.round(camX * snap) / snap; BF.cam.y = Math.round(camY * snap) / snap;
}
function bfS(x, y) { const k = BF.dpr; return [Math.round((x - BF.cam.x) * BF.scale * k) / k, Math.round((y - BF.cam.y) * BF.scale * k) / k]; }
// V108: chữ trên đầu vẽ (viền + chữ) một lần vào canvas nhỏ rồi dán lại mỗi khung hình.
const BF_LABELS = new Map();
let __bfMeasure = null;
try { document.fonts?.addEventListener?.('loadingdone', () => BF_LABELS.clear()); } catch (e) { }
function bfLabel(ctx, text, x, y, color, size = 12, weight = 600) {
    const k = BF.dpr || 1, key = `${text}|${color}|${size}|${weight}|${k}`;
    let c = BF_LABELS.get(key);
    if (!c) {
        const font = `${weight} ${size}px "Be Vietnam Pro", system-ui, sans-serif`;
        __bfMeasure = __bfMeasure || document.createElement('canvas').getContext('2d');
        __bfMeasure.font = font;
        const w = Math.ceil(__bfMeasure.measureText(text).width) + 8, h = size + 8;
        c = document.createElement('canvas');
        c.width = Math.ceil(w * k); c.height = Math.ceil(h * k); c.lw = w; c.lh = h;
        const g = c.getContext('2d');
        g.scale(k, k); g.font = font; g.textAlign = 'center'; g.textBaseline = 'bottom';
        g.lineWidth = 3; g.lineJoin = 'round'; g.strokeStyle = 'rgba(6,10,11,.85)'; g.strokeText(text, w / 2, h - 3);
        g.fillStyle = color; g.fillText(text, w / 2, h - 3);
        if (BF_LABELS.size > 400) BF_LABELS.delete(BF_LABELS.keys().next().value);
        BF_LABELS.set(key, c);
    }
    ctx.drawImage(c, Math.round((x - c.lw / 2) * k) / k, Math.round((y - c.lh + 3) * k) / k, c.lw, c.lh);
}
function bfDrawIdle() {
    const ctx = BF.ctx; if (!ctx) return;
    ctx.setTransform(BF.dpr, 0, 0, BF.dpr, 0, 0);
    ctx.fillStyle = '#0c1416'; ctx.fillRect(0, 0, BF.cssW, BF.cssH);
}
function bfNearestPlayer(r) {
    let best = { x: BF.me.x, y: BF.me.y, d: Math.hypot(BF.me.x - r.x, BF.me.y - r.y) };
    for (const p of BF.players.values()) {
        const d = Math.hypot(p.x - r.x, p.y - r.y);
        if (d < best.d) best = { x: p.x, y: p.y, d };
    }
    return best;
}
function bfSprite(ctx, img, sx, sy, sw, sh, footX, footY, px, flip) {
    // footX/footY: toạ độ màn hình của điểm chân; px: kích thước 1 pixel nghệ thuật trên màn hình.
    const w = sw * px, h = sh * px;
    const x = Math.round((footX - w / 2) * BF.dpr) / BF.dpr, y = Math.round((footY - h) * BF.dpr) / BF.dpr;
    if (flip) { ctx.save(); ctx.translate(x + w, y); ctx.scale(-1, 1); ctx.drawImage(img, sx, sy, sw, sh, 0, 0, w, h); ctx.restore(); }
    else ctx.drawImage(img, sx, sy, sw, sh, x, y, w, h);
}
function bfShadow(ctx, x, y, rx) {
    ctx.fillStyle = 'rgba(0,0,0,.28)';
    ctx.beginPath(); ctx.ellipse(x, y, rx, rx * 0.32, 0, 0, Math.PI * 2); ctx.fill();
}
function bfDraw(t) {
    const ctx = BF.ctx; if (!ctx) return;
    const S = BF.scale, W = BF.cssW, H = BF.cssH, cfg = BF.cfg;
    ctx.setTransform(BF.dpr, 0, 0, BF.dpr, 0, 0);
    ctx.imageSmoothingEnabled = false;
    ctx.fillStyle = '#070c0d'; ctx.fillRect(0, 0, W, H);
    if (!BF.ground && BF.map && BF_ART.ready) bfBuildWorld(BF.map);
    const [ox, oy] = bfS(0, 0);
    if (BF.ground) {
        // V108: chỉ cắt phần nền đang thấy rồi phóng (không phóng cả bản đồ mỗi khung hình).
        const gx0 = Math.max(0, Math.floor(BF.cam.x / BF_PX)), gy0 = Math.max(0, Math.floor(BF.cam.y / BF_PX));
        const gx1 = Math.min(BF.ground.width, Math.ceil((BF.cam.x + W / S) / BF_PX) + 1), gy1 = Math.min(BF.ground.height, Math.ceil((BF.cam.y + H / S) / BF_PX) + 1);
        if (gx1 > gx0 && gy1 > gy0) {
            const [dx, dy] = bfS(gx0 * BF_PX, gy0 * BF_PX);
            ctx.drawImage(BF.ground, gx0, gy0, gx1 - gx0, gy1 - gy0, dx, dy, (gx1 - gx0) * BF_PX * S, (gy1 - gy0) * BF_PX * S);
        }
    }
    else { ctx.fillStyle = '#16302a'; ctx.fillRect(ox, oy, cfg.w * S, cfg.h * S); }
    ctx.strokeStyle = 'rgba(212,166,74,.35)'; ctx.lineWidth = 2; ctx.strokeRect(ox, oy, cfg.w * S, cfg.h * S);

    const me = BF.me, [mx, my] = bfS(me.x, me.y);
    if (BF.sel) {
        ctx.strokeStyle = 'rgba(232,202,142,.30)'; ctx.setLineDash([4, 6]); ctx.lineWidth = 1;
        ctx.beginPath(); ctx.arc(mx, my, cfg.attack_range * S, 0, Math.PI * 2); ctx.stroke(); ctx.setLineDash([]);
    }
    if (BF.moveTo) {
        const [tx, ty] = bfS(BF.moveTo.x, BF.moveTo.y), pulse = 5 + 3 * Math.sin(t / 150);
        ctx.strokeStyle = 'rgba(232,202,142,.85)'; ctx.lineWidth = 2;
        ctx.strokeRect(Math.round(tx - pulse), Math.round(ty - pulse * 0.5), Math.round(pulse * 2), Math.round(pulse));
    }
    const ents = [];
    const now = bfServerNow(), px = BF_PX * S;
    const D = BF_ART.atlas?.decor;
    if (D && BF_ART.img.decor) for (const d of BF.deco) ents.push({ y: d.y, draw: () => { const [x, y] = bfS(d.x, d.y); if (x > -80 && x < W + 80 && y > -10 && y < H + 120) bfSprite(ctx, BF_ART.img.decor, d.k * D.w, d.ti * D.h, D.w, D.h, x, y + 2 * px, px, d.flip); } });
    for (const m of BF.monsters) ents.push({ y: m.y, draw: () => bfDrawMonster(ctx, m, t, now) });
    for (const p of BF.players.values()) ents.push({ y: p.y, draw: () => bfDrawPlayer(ctx, p, false, t) });
    ents.push({ y: me.y, draw: () => bfDrawPlayer(ctx, { ...(BF.meInfo || {}), x: me.x, y: me.y, dir: me.dir, moving: me.moving, ten: player?.ten || 'Bạn', gt: Number(player?.gioi_tinh || 0) }, true, t) });
    ents.sort((a, b) => a.y - b.y).forEach(e => e.draw());
    bfDrawMinimap(ctx, now);
}
function bfDrawMonster(ctx, m, t, now) {
    const S = BF.scale, [x, y] = bfS(m.x, m.y);
    if (x < -120 || y < -60 || x > BF.cssW + 120 || y > BF.cssH + 160) return;
    if (!m.alive) {
        if (Number(m.respawn_at) > 0) {
            const left = Math.max(0, Math.ceil(Number(m.respawn_at) - now));
            ctx.globalAlpha = 0.45; bfLabel(ctx, `⏳ ${left}s`, x, y, '#8f887a', 11, 500); ctx.globalAlpha = 1;
        }
        return;
    }
    const type = Number(m.type || 0), r = BF.mr.get(m.slot) || {};
    const px = (type === 2 ? 3 : BF_PX) * S;
    const sel = BF.sel?.kind === 'm' && Number(BF.sel.slot) === Number(m.slot);
    const cell = BF_ART.ready ? bfMonsterCell(m.ten, r.moving ? Math.floor(t / 140 + m.slot) % 4 : 0) : null;
    const sw = cell ? cell.w * px : 60, sh = cell ? cell.h * px : 50;
    const idleBob = !r.moving && Math.floor(t / 520 + m.slot) % 2 ? px : 0;
    // Vùng phát hiện: hiện khi người chơi tới gần.
    const near = !m.busy && bfDist(BF.me, m) < BF.cfg.aggro_radius * 2.2 && bfDist(BF.me, { x: BF.cfg.spawn[0], y: BF.cfg.spawn[1] }) > BF.cfg.safe_radius;
    if (near) {
        ctx.fillStyle = 'rgba(196,71,58,.10)'; ctx.strokeStyle = 'rgba(224,121,107,.55)'; ctx.setLineDash([3, 4]); ctx.lineWidth = 1;
        ctx.beginPath(); ctx.ellipse(x, y, BF.cfg.aggro_radius * S, BF.cfg.aggro_radius * S * 0.5, 0, 0, Math.PI * 2); ctx.fill(); ctx.stroke(); ctx.setLineDash([]);
    }
    bfShadow(ctx, x, y, sw * 0.32);
    if (type === 2) { ctx.fillStyle = `rgba(196,71,58,${0.16 + 0.08 * Math.sin(t / 300)})`; ctx.beginPath(); ctx.ellipse(x, y - sh * 0.35, sw * 0.55, sh * 0.5, 0, 0, Math.PI * 2); ctx.fill(); }
    else if (type === 1) { ctx.fillStyle = `rgba(165,134,210,${0.14 + 0.06 * Math.sin(t / 340)})`; ctx.beginPath(); ctx.ellipse(x, y - sh * 0.35, sw * 0.5, sh * 0.45, 0, 0, Math.PI * 2); ctx.fill(); }
    if (m.busy) { ctx.strokeStyle = `rgba(224,121,107,${0.5 + 0.3 * Math.sin(t / 200)})`; ctx.lineWidth = 2; ctx.beginPath(); ctx.ellipse(x, y, sw * 0.42, sw * 0.15, 0, 0, Math.PI * 2); ctx.stroke(); }
    if (sel) { ctx.strokeStyle = '#e8ca8e'; ctx.lineWidth = 2; ctx.setLineDash([6, 4]); ctx.lineDashOffset = -t / 60; ctx.beginPath(); ctx.ellipse(x, y, sw * 0.45, sw * 0.17, 0, 0, Math.PI * 2); ctx.stroke(); ctx.setLineDash([]); ctx.lineDashOffset = 0; }
    ctx.globalAlpha = m.busy ? 0.8 : 1;
    if (cell) bfSprite(ctx, BF_ART.img.mon, cell.sx, cell.sy, cell.w, cell.h, x, y + 2 * px - idleBob, px, (r.dir || 1) < 0);
    else { ctx.font = `${Math.round(sh * 0.7)}px serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'bottom'; ctx.fillText(type === 2 ? '👹' : type === 1 ? '🐯' : '🐺', x, y); }
    ctx.globalAlpha = 1;
    const top = y - sh + 2 * px - 4, bw = Math.max(40, Math.round(sw * 0.62)), pct = Math.max(0, Math.min(1, Number(m.hp) / Math.max(1, Number(m.hp_max))));
    ctx.fillStyle = 'rgba(6,10,11,.85)'; ctx.fillRect(Math.round(x - bw / 2 - 1), Math.round(top - 1), bw + 2, 6);
    ctx.fillStyle = pct > 0.5 ? '#5fb89b' : pct > 0.2 ? '#d4a64a' : '#c4473a'; ctx.fillRect(Math.round(x - bw / 2), Math.round(top), Math.round(bw * pct), 4);
    bfLabel(ctx, (m.busy ? '⚔ ' : '') + m.ten, x, top - 3, type === 2 ? '#e0796b' : type === 1 ? '#c7aef0' : '#ece4d2', 11, type ? 700 : 500);
    if (near && bfDist(BF.me, m) < BF.cfg.aggro_radius * 1.6) bfLabel(ctx, '!', x + bw / 2 + 6, top + 4 - Math.abs(Math.sin(t / 160)) * 4, '#ff6a5a', 16, 800);
}
function bfDrawPlayer(ctx, p, isMe, t) {
    const S = BF.scale, [x, y] = bfS(p.x, p.y);
    if (x < -80 || y < -140 || x > BF.cssW + 80 || y > BF.cssH + 140) return;
    const sel = !isMe && BF.sel?.kind === 'p' && Number(BF.sel.id) === Number(p.id);
    const ally = !isMe && bfInMyParty(p.id);
    const g = Number(p.gt) === 1 ? 1 : 0, hero = BF_ART.atlas?.hero?.[String(g)], img = BF_ART.img['hero' + g];
    const px = BF_PX * S;
    const fw = hero ? hero.w : 31, fh = hero ? hero.h : 47;
    bfShadow(ctx, x, y, fw * px * 0.3);
    if (isMe || ally || sel) {
        ctx.strokeStyle = isMe ? 'rgba(232,202,142,.9)' : sel ? '#e0796b' : 'rgba(147,214,191,.9)';
        ctx.lineWidth = 2; ctx.beginPath(); ctx.ellipse(x, y, fw * px * 0.36, fw * px * 0.12, 0, 0, Math.PI * 2); ctx.stroke();
    }
    if (img && hero) {
        const frame = p.moving ? 2 + Math.floor(t / 120) % 4 : Math.floor(t / 700) % 2;
        bfSprite(ctx, img, frame * fw, 0, fw, fh, x, y + 2 * px, px, Number(p.dir || 1) < 0);
    } else {
        ctx.fillStyle = isMe ? '#d4a64a' : ally ? '#5fb89b' : '#bdb4a2';
        ctx.fillRect(Math.round(x - 10), Math.round(y - 40), 20, 40);
    }
    const tag = p.busy === 'pvp' ? '⚔ ' : p.busy === 'pve' ? '🗡 ' : '';
    const crown = BF.party && Number(BF.party.leader_id) === Number(isMe ? bfMyId() : p.id) && (isMe || ally) ? '👑 ' : '';
    bfLabel(ctx, crown + tag + (p.ten || ''), x, y - fh * px + 2 * px - 2, isMe ? '#e8ca8e' : ally ? '#93d6bf' : '#ece4d2', 12, isMe ? 700 : 600);
}
// V108: nền bản đồ nhỏ thu nhỏ một lần rồi dùng lại (trước đây ~2,7 ms mỗi khung hình).
function bfMiniBg(mw, mh) {
    const key = `${mw}x${Math.round(mh)}@${BF.dpr}`;
    if (BF.miniBg && BF.miniBgKey === key && BF.miniBgSrc === BF.ground) return BF.miniBg;
    const c = document.createElement('canvas');
    c.width = Math.round(mw * BF.dpr); c.height = Math.round(mh * BF.dpr);
    const g = c.getContext('2d');
    g.imageSmoothingEnabled = true; g.globalAlpha = 0.75;
    g.drawImage(BF.ground, 0, 0, c.width, c.height);
    BF.miniBg = c; BF.miniBgKey = key; BF.miniBgSrc = BF.ground;
    return c;
}
function bfDrawMinimap(ctx, now) {
    const cfg = BF.cfg, mw = BF.cssW < 640 ? 96 : 150, mh = mw * cfg.h / cfg.w, pad = 10;
    const x0 = BF.cssW - mw - pad, y0 = pad, k = mw / cfg.w;
    ctx.fillStyle = 'rgba(8,14,15,.85)'; ctx.fillRect(x0 - 2, y0 - 2, mw + 4, mh + 4);
    if (BF.ground) ctx.drawImage(bfMiniBg(mw, mh), x0, y0, mw, mh);
    ctx.strokeStyle = 'rgba(212,166,74,.5)'; ctx.lineWidth = 1; ctx.strokeRect(x0 - 2, y0 - 2, mw + 4, mh + 4);
    for (const m of BF.monsters) {
        if (!m.alive) continue;
        ctx.fillStyle = Number(m.type) === 2 ? '#ff6a5a' : Number(m.type) === 1 ? '#c7aef0' : '#f4efe2';
        const s = Number(m.type) === 2 ? 4 : 3;
        ctx.fillRect(Math.round(x0 + m.x * k - s / 2), Math.round(y0 + m.y * k - s / 2), s, s);
    }
    for (const p of BF.players.values()) { ctx.fillStyle = bfInMyParty(p.id) ? '#93d6bf' : '#7fa7c9'; ctx.fillRect(Math.round(x0 + p.x * k - 1.5), Math.round(y0 + p.y * k - 1.5), 3, 3); }
    ctx.fillStyle = '#e8ca8e'; ctx.fillRect(Math.round(x0 + BF.me.x * k - 2), Math.round(y0 + BF.me.y * k - 2), 4, 4);
    ctx.strokeStyle = 'rgba(232,202,142,.6)';
    ctx.strokeRect(x0 + BF.cam.x * k, y0 + BF.cam.y * k, (BF.cssW / BF.scale) * k, (BF.cssH / BF.scale) * k);
}

// --- điều khiển ---
function bfTyping(e) {
    const el = e.target;
    return !!(el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)));
}
const BF_KEYS = new Set(['w', 'a', 's', 'd', 'arrowup', 'arrowdown', 'arrowleft', 'arrowright']);
window.addEventListener('keydown', e => {
    if (!BF.active || bfTyping(e) || e.ctrlKey || e.metaKey || e.altKey) return;
    const k = String(e.key || '').toLowerCase();
    if (!BF_KEYS.has(k)) return;
    if (!bfCanMove()) return;
    BF.keys.add(k);
    e.preventDefault();
});
window.addEventListener('keyup', e => { BF.keys.delete(String(e.key || '').toLowerCase()); });
window.addEventListener('blur', () => BF.keys.clear());
function bfBindCanvas() {
    const cv = $('bfCanvas');
    BF.canvas = cv;
    // Chuột: phản hồi ngay khi nhấn. Cảm ứng: chỉ tính là chạm khi ngón tay gần như không di chuyển
    // để vẫn cuộn trang được bằng cách vuốt trên bản đồ.
    let down = null;
    const tapAt = e => {
        if (!BF.ok || !bfCanMove()) return;
        const rect = cv.getBoundingClientRect();
        bfHandleTap(BF.cam.x + (e.clientX - rect.left) / BF.scale, BF.cam.y + (e.clientY - rect.top) / BF.scale);
    };
    cv.addEventListener('pointerdown', e => {
        if (e.pointerType === 'mouse') { if (e.button === 0) { cv.focus({ preventScroll: true }); tapAt(e); } return; }
        down = { x: e.clientX, y: e.clientY, t: performance.now(), id: e.pointerId };
    });
    cv.addEventListener('pointerup', e => {
        if (!down || e.pointerId !== down.id) return;
        const ok = Math.hypot(e.clientX - down.x, e.clientY - down.y) < 12 && performance.now() - down.t < 600;
        down = null;
        if (ok) tapAt(e);
    });
    cv.addEventListener('pointercancel', () => { down = null; });
    if ('ResizeObserver' in window) { BF.ro = new ResizeObserver(() => { if (BF.active) bfResize(); }); BF.ro.observe($('bfStageWrap')); }
    else window.addEventListener('resize', () => { if (BF.active) bfResize(); });
}
function bfHandleTap(wx, wy) {
    const hitR = 34 / Math.max(0.6, BF.scale);
    let best = null, bestD = Infinity;
    for (const m of BF.monsters) {
        if (!m.alive) continue;
        const d = Math.hypot(m.x - wx, m.y - wy);
        if (d < hitR * (Number(m.type) === 2 ? 1.3 : 1) && d < bestD) { best = { kind: 'm', slot: m.slot }; bestD = d; }
    }
    for (const p of BF.players.values()) {
        const d = Math.hypot(p.x - wx, (p.y - 28) - wy);
        if (d < hitR && d < bestD) { best = { kind: 'p', id: p.id }; bestD = d; }
    }
    BF.pending = null;
    if (best) {
        BF.sel = best;
        const tgt = best.kind === 'm' ? bfMonster(best.slot) : BF.players.get(Number(best.id));
        if (tgt && bfDist(BF.me, tgt) > BF.cfg.attack_range * 0.85) bfApproach(tgt);
        else BF.moveTo = null;
    } else {
        BF.moveTo = { x: Math.min(BF.cfg.w - 20, Math.max(20, wx)), y: Math.min(BF.cfg.h - 20, Math.max(20, wy)) };
    }
    bfRenderTarget();
}
function bfApproach(tgt) {
    const d = bfDist(BF.me, tgt), stop = BF.cfg.attack_range * 0.6;
    if (d <= stop) { BF.moveTo = null; return; }
    const k = (d - stop) / d;
    BF.moveTo = { x: BF.me.x + (tgt.x - BF.me.x) * k, y: BF.me.y + (tgt.y - BF.me.y) * k };
}

// --- hành động ---
async function bfAttack(slot) {
    const m = bfMonster(slot);
    if (!m || !m.alive) return toast('Yêu thú này đã bị hạ.', true);
    if (m.busy) return toast('Yêu thú đang bị đạo hữu khác giao chiến.', true);
    if (!bfIsLeader()) return toast('Chỉ Đội Trưởng mới được dẫn đội chọn quái.', true);
    if (bfDist(BF.me, m) > BF.cfg.attack_range - 4) {
        BF.sel = { kind: 'm', slot: m.slot }; BF.pending = { kind: 'm', slot: m.slot }; bfApproach(m);
        toast(`🏃 Đang tiến tới ${m.ten}...`);
        return;
    }
    if (BF.busyAction) return;
    BF.busyAction = true;
    try {
        if (BF.sentX !== BF.me.x || BF.sentY !== BF.me.y) {
            const x = Math.round(BF.me.x * 10) / 10, y = Math.round(BF.me.y * 10) / 10;
            BF.sentX = BF.me.x; BF.sentY = BF.me.y;
            if (!bfWsSend({ type: 'bf_pos', x, y })) await api('/api/chien-truong/vi-tri', { method: 'POST', body: JSON.stringify({ x, y }) }).catch(() => { });
            else await bfSleep(60);
        }
        BF.keys.clear(); BF.moveTo = null;
        const r = await api('/api/chien-truong/tan-cong', { method: 'POST', body: JSON.stringify({ slot_no: Number(slot) }) });
        applyCombatResponse(r);
        if (r.message) toast(r.message);
    } catch (e) {
        // Server còn giữ một trận của mình (vd. bị yêu thú khác kéo vào) thì mở lại trận đó thay vì chỉ báo lỗi.
        if (/đang chiến đấu/.test(e.message || '')) { toast('Bạn đang ở trong một trận, đang mở lại màn chiến đấu...', true); loadCombatState(); }
        else toast(e.message, true);
    }
    finally { BF.busyAction = false; }
}
async function bfChallenge(uid, confirmed = false) {
    const p = BF.players.get(Number(uid));
    if (!p) return;
    if (bfDist(BF.me, p) > BF.cfg.attack_range - 4) {
        BF.sel = { kind: 'p', id: p.id }; BF.pending = { kind: 'p', id: p.id }; bfApproach(p);
        return toast(`🏃 Đang tiến tới ${p.ten}...`);
    }
    if (!confirmed && !(await ttConfirm({ title: 'Ra tay', message: `Khiêu chiến ${p.ten} ngay tại Chiến Trường? Người thua sẽ bị cướp Cơ Duyên hoặc tài nguyên theo luật Đối Chiến.`, confirmText: 'Ra tay', danger: true }))) return;
    if (BF.busyAction) return;
    BF.busyAction = true;
    try {
        const r = await api('/api/chien-truong/khieu-chien', { method: 'POST', body: JSON.stringify({ target_id: Number(uid) }) });
        toast(r.message);
        if (r.battle) renderPvpBattle(r.battle);
    } catch (e) { toast(e.message, true); }
    finally { BF.busyAction = false; }
}

// --- giao diện phụ ---
// V108: chỉ ghi DOM khi nội dung thật sự đổi; khoảng cách làm tròn 10 đơn vị để không đổi liên tục khi đi.
function bfSetHTML(el, html) {
    if (el.__bfHtml === html) return;
    el.__bfHtml = html;
    el.innerHTML = html;
}
function bfRoundDist(d) { return Math.round(d / 10) * 10; }
function bfRenderStatus() {
    const box = $('bfStatus'); if (!box) return;
    if (!BF.ok) { box.textContent = 'Bạn chưa ở trong Chiến Trường.'; return; }
    const alive = BF.monsters.filter(m => m.alive), boss = alive.find(m => Number(m.type) === 2);
    const conn = realtimeConnected() ? '<span class="bf-dot ok"></span>Thời gian thực' : '<span class="bf-dot"></span>Đồng bộ dự phòng';
    bfSetHTML(box, `<span>🐺 <b>${alive.length}</b>/${BF.cfg.max_quai || 20} yêu thú</span><span>👥 <b>${BF.players.size + 1}</b> đạo hữu</span><span>${boss ? `👹 Thủ Lĩnh: <b>${esc(boss.ten)}</b>` : '👹 Chưa có Thủ Lĩnh'}</span><span class="bf-conn">${conn}</span>`);
}
function bfRenderTarget() {
    const box = $('bfTarget'); if (!box) return;
    const sel = BF.sel;
    if (!BF.ok) { bfSetHTML(box, '<h3 class="bf-card-title">Mục tiêu</h3><p class="muted">Truyền Tống tới một bản đồ chiến đấu để bắt đầu.</p>'); return; }
    if (!sel) { bfSetHTML(box, '<h3 class="bf-card-title">Mục tiêu</h3><p class="muted">Nhấp/chạm vào yêu thú hoặc đạo hữu trên bản đồ để xem thông tin và ra tay.</p>'); return; }
    if (sel.kind === 'm') {
        const m = bfMonster(sel.slot);
        if (!m || !m.alive) { BF.sel = null; return bfRenderTarget(); }
        const t = Number(m.type || 0), tn = t === 2 ? 'Thủ Lĩnh' : t === 1 ? 'Tinh Anh' : 'Quái thường';
        const d = bfDist(BF.me, m), inRange = d <= BF.cfg.attack_range - 4, pct = Math.max(0, Math.min(100, Number(m.hp) / Math.max(1, Number(m.hp_max)) * 100));
        const leader = bfIsLeader();
        const regen = Number(m.hp) < Number(m.hp_max) ? (bfServerNow() - Number(m.last_hit_at || 0) >= Number(BF.cfg.regen_delay || 60) ? ' · đang hồi phục' : ' · bị thương') : '';
        let note = m.busy ? '⚔️ Đang bị đạo hữu khác giao chiến' : !leader ? '👑 Chỉ Đội Trưởng được chọn quái' : inRange ? '✅ Trong tầm ra tay' : `📏 Cách ${bfRoundDist(d)} · cần ≤ ${BF.cfg.attack_range}`;
        bfSetHTML(box, `<div class="bf-target-art">${bfMonsterImg(m.ten) || (t === 2 ? '👹' : t === 1 ? '🐯' : '🐺')}</div><h3 class="bf-card-title">${esc(m.ten)}</h3>
            <p class="bf-sub">${tn} · Cảnh giới ${m.canh_gioi} tầng ${m.tang || 1}</p>
            <div class="bf-hp"><i style="width:${pct.toFixed(1)}%"></i><span>HP ${bfNum(m.hp)} / ${bfNum(m.hp_max)}${regen}</span></div>
            <p class="bf-stats">ATK ${bfNum(m.atk)} · DEF ${bfNum(m.def)} · SPD ${bfNum(m.toc_do)}</p>
            <p class="bf-note">${note}</p>
            <div class="actions"><button class="red" ${m.busy || !leader ? 'disabled' : ''} onclick="bfAttack(${m.slot})">${ICON_SWORD} ${BF.party && BF.party.members.length > 1 ? 'Dẫn đội tấn công' : 'Tấn công'}</button><button class="ghost small" onclick="BF.sel=null;BF.pending=null;bfRenderTarget()">Bỏ chọn</button></div>`);
        return;
    }
    const p = BF.players.get(Number(sel.id));
    if (!p) { BF.sel = null; return bfRenderTarget(); }
    const d = bfDist(BF.me, p), inRange = d <= BF.cfg.attack_range - 4, ally = bfInMyParty(p.id);
    const canInvite = !ally && bfIsLeader() && (!BF.party || BF.party.members.length < (BF.cfg.party_max || 3)) && !Number(p.doi);
    bfSetHTML(box, `<h3 class="bf-card-title">${ally ? '🤝' : '🧙'} ${esc(p.ten)}</h3>
        <p class="bf-sub">${esc(p.cg || '')}${ally ? ' · Đồng đội' : Number(p.doi) ? ' · Đã có Tổ Đội' : ''}${p.busy === 'pve' ? ' · đang săn yêu thú' : p.busy === 'pvp' ? ' · đang Đối Chiến' : ''}</p>
        <p class="bf-note">${inRange ? '✅ Trong tầm ra tay' : `📏 Cách ${bfRoundDist(d)}`}</p>
        <div class="actions">
            <button class="blue small" ${canInvite ? '' : 'disabled'} onclick="bfInvite(${p.id})">👥 Mời Tổ Đội</button>
            <button class="red small" ${ally || p.busy ? 'disabled' : ''} onclick="bfChallenge(${p.id})">${ICON_SWORD} Khiêu chiến</button>
            <button class="ghost small" onclick="BF.sel=null;BF.pending=null;bfRenderTarget()">Bỏ chọn</button>
        </div>`);
}

// ---------- 4. Tổ Đội ----------
function bfSetParty(r) {
    if (!r || !('party' in r)) return;
    BF.party = r.party || null;
    BF.invites = r.invites || [];
    const me = bfMyId();
    if (BF.meInfo) BF.meInfo.doi = BF.party ? BF.party.id : 0;
    for (const box of document.querySelectorAll('[data-bf-party]')) {
        let html = '';
        if (BF.invites.length) {
            html += `<div class="bf-invites">${BF.invites.map(i => `<div class="bf-invite"><span>📨 <b>${esc(i.tu_ten)}</b> mời bạn vào Tổ Đội (${i.so_nguoi}/${BF.cfg.party_max || 3})</span><span class="actions"><button class="blue small" onclick="bfAcceptInvite(${i.id})">Gia nhập</button><button class="ghost small" onclick="bfDeclineInvite(${i.id})">Từ chối</button></span></div>`).join('')}</div>`;
        }
        if (BF.party) {
            const leader = Number(BF.party.leader_id) === me;
            html += `<ol class="bf-members">${BF.party.members.map((m, i) => `<li class="${Number(m.user_id) === me ? 'is-me' : ''}">
                <span class="bf-member-rank">${m.is_leader ? '👑' : 'TV ' + i}</span>
                <span class="bf-member-name">${esc(m.ten)}<small>${esc(m.ban_do_ten || '')}</small></span>
                ${leader && !m.is_leader ? `<button class="ghost small" onclick="bfKick(${m.user_id})">Mời rời</button>` : ''}
            </li>`).join('')}</ol>
            <p class="muted bf-party-note">Đội Trưởng chọn quái; thành viên cùng bản đồ tự tham chiến. Cùng SPD thì Đội Trưởng → TV 1 → TV 2 ra đòn trước.</p>
            <div class="actions"><button class="ghost small" onclick="bfLeaveParty()">Rời Tổ Đội</button></div>`;
        } else {
            html += `<p class="muted">Bạn đang xuất đấu đơn. Trên Chiến Trường, chọn một đạo hữu rồi bấm <b>Mời Tổ Đội</b> để lập đội (tối đa ${BF.cfg.party_max || 3} người).</p>`;
        }
        box.innerHTML = html;
    }
}
async function bfLoadParty() {
    if (!token) return;
    try { bfSetParty(await api('/api/to-doi')); } catch (e) { }
}
async function bfPartyCall(path, body) {
    try {
        const r = await api(path, { method: 'POST', body: body ? JSON.stringify(body) : undefined });
        if (r.message) toast(r.message);
        bfSetParty(r);
        bfRenderTarget();
    } catch (e) { toast(e.message, true); }
}
const bfInvite = uid => bfPartyCall('/api/to-doi/moi', { target_id: Number(uid) });
const bfAcceptInvite = id => bfPartyCall('/api/to-doi/chap-nhan', { invite_id: Number(id) });
const bfDeclineInvite = id => bfPartyCall('/api/to-doi/tu-choi', { invite_id: Number(id) });
async function bfKick(uid) {
    const m = BF.party?.members?.find(x => Number(x.user_id) === Number(uid));
    if (!(await ttConfirm({ title: 'Mời rời đội', message: `Mời ${m?.ten || 'thành viên'} rời Tổ Đội?`, confirmText: 'Mời rời', danger: true }))) return;
    bfPartyCall('/api/to-doi/kick', { target_id: Number(uid) });
}
async function bfLeaveParty() {
    if (!(await ttConfirm({ title: 'Rời Tổ Đội', message: 'Rời Tổ Đội hiện tại? Nếu bạn là Đội Trưởng, quyền dẫn đội sẽ chuyển cho thành viên kế tiếp.', confirmText: 'Rời đội', danger: true }))) return;
    bfPartyCall('/api/to-doi/roi');
}

// ---------- 5. Trận đấu tổ đội trong Battle Popup ----------
const BF_TURN_ACTIONS = ['openSkillPicker', 'openCombatBag', 'combatNormal', 'combatFlee', 'toggleVipAutoCombat'];
function bfRenderBattleParty(b) {
    const bar = $('battlePartyBar'); if (!bar) return;
    const party = b?.active ? b.party : null;
    __bfBattle = party ? { ...party, localSkew: Number(party.server_time || 0) * 1000 - Date.now() } : null;
    const myTurn = !party || !!party.my_turn;
    for (const btn of $('combatActions')?.querySelectorAll('button') || []) {
        const fn = String(btn.getAttribute('onclick') || '').split('(')[0];
        if (!BF_TURN_ACTIONS.includes(fn)) continue;
        if (fn === 'toggleVipAutoCombat') continue;
        btn.disabled = !myTurn;
    }
    $('battleModal')?.classList.toggle('bf-waiting', !myTurn);
    if (!party) { bar.classList.add('hidden'); bar.innerHTML = ''; return; }
    bar.classList.remove('hidden');
    const order = party.order.map(o => `<li class="${o.active ? 'is-active' : ''}${o.k === 'm' ? ' is-monster' : ''}${o.is_me ? ' is-me' : ''}"><span>${o.k === 'm' ? '👹 ' : ''}${esc(o.ten)}</span><small>${bfNum(o.spd)} SPD</small></li>`).join('');
    const members = party.solo ? '' : `<div class="bf-battle-members">${party.members.map(m => {
        const pct = Math.max(0, Math.min(100, Number(m.hp) / Math.max(1, Number(m.hp_max)) * 100));
        const st = m.state === 'alive' ? '' : m.state === 'dead' ? ' · 💀 Bại trận' : m.state === 'fled' ? ' · 💨 Đã rút' : ' · ⏱️ Rời trận';
        return `<div class="bf-bm${m.state !== 'alive' ? ' is-out' : ''}${m.is_me ? ' is-me' : ''}"><b>${m.is_leader ? '👑 ' : ''}${esc(m.ten)}${st}</b><span class="bf-hp sm"><i style="width:${pct.toFixed(0)}%"></i><span>${bfNum(m.hp)} / ${bfNum(m.hp_max)}</span></span></div>`;
    }).join('')}</div>`;
    bar.innerHTML = `<div class="bf-turn-line ${myTurn ? 'is-mine' : ''}"><span>${myTurn ? '🗡️ Đến lượt bạn ra đòn' : `⏳ Đang chờ <b>${esc(party.current_ten || '')}</b>`}</span><b id="bfTurnClock" class="bf-turn-clock"></b></div>
        <ol class="bf-order" aria-label="Thứ tự ra đòn vòng ${party.round}">${order}</ol>${members}`;
    const turn = $('battleTurn'); if (turn) turn.textContent = `Vòng ${party.round}`;
    bfTickTurnClock();
}
function bfTickTurnClock() {
    const el = $('bfTurnClock'); if (!el || !__bfBattle) return;
    const dl = Number(__bfBattle.deadline || 0);
    if (!dl) { el.textContent = ''; return; }
    const left = Math.max(0, Math.ceil(dl - (Date.now() + __bfBattle.localSkew) / 1000));
    el.textContent = left + 's';
    el.classList.toggle('is-low', left <= 8);
}
const __renderBattleV104 = renderBattle;
renderBattle = function (b) {
    __renderBattleV104(b);
    bfRenderBattleParty(b);
    const orb = document.querySelector('#pveEnemyFighter .monster-orb');
    if (orb && b?.active && b.monster?.ten) {
        bfLoadArt().then(() => {
            const img = bfMonsterImg(b.monster.ten, 'bf-orb-sprite');
            if (img && orb.dataset.monster !== b.monster.ten) { orb.innerHTML = img; orb.dataset.monster = b.monster.ten; orb.classList.add('has-sprite'); }
        });
    }
};
let __bfStateBusy = false, __bfStateTimer = null, __bfStateAgain = false;
loadCombatState = async function () {
    // V108: đang có lượt tải dở thì xếp hàng thêm một lượt, không bỏ qua; trước đây bị kéo vào trận
    // đúng lúc đang tải trạng thái cũ thì màn hình không hiện trận nhưng server báo "đang chiến đấu".
    if (__bfStateBusy) { __bfStateAgain = true; return; }
    __bfStateBusy = true;
    try {
        const r = await api('/api/combat/state');
        player = r.player; renderPlayer();
        renderBattle(r.battle);
        renderCombatSkillEffects(r.effects || []);
        if (r.result?.ended) {
            showPveResult(r.result);
            loadInventory();
            refreshLichLuyenAfterCombat();
            if (BF.active) bfReload(false);
        } else if (r.result?.left) {
            toast(r.result.afk ? '⏱️ Bạn quá giờ nhiều lượt nên đã bị đưa khỏi trận.' : '💨 Bạn đã rời trận.', !!r.result.afk);
            if (BF.active) bfReload(false);
        }
    } catch (e) { } finally {
        __bfStateBusy = false;
        if (__bfStateAgain) { __bfStateAgain = false; setTimeout(() => loadCombatState(), 0); }
    }
};
function bfQueueStateRefresh() {
    clearTimeout(__bfStateTimer);
    __bfStateTimer = setTimeout(() => loadCombatState(), 120);
}
const __applyCombatResponseV104 = applyCombatResponse;
applyCombatResponse = function (r) {
    __applyCombatResponseV104(r);
    if (r?.result?.left) toast('💨 Bạn đã rời trận.', false);
    if (r?.result?.ended && BF.active) setTimeout(() => bfReload(false), 300);
};
setInterval(() => {
    bfTickTurnClock();
    if (!__combatLocked || !__bfBattle || document.hidden) return;
    const late = Number(__bfBattle.deadline || 0) && Date.now() + __bfBattle.localSkew > Number(__bfBattle.deadline) * 1000 + 1500;
    // Không có WebSocket: hỏi trạng thái định kỳ khi đang chờ đồng đội/quái; quá giờ thì đồng bộ lại.
    if ((!__bfBattle.my_turn && !realtimeConnected()) || late) loadCombatState();
}, 2000);
toggleVipAutoCombat = async function () {
    if (!(player && player.isvip)) return toast('Tự động đánh là đặc quyền VIP.', true);
    if (!__combatLocked) return toast('Chưa có trận chiến đang diễn ra.', true);
    if (__vipAutoCombat) { stopVipAutoCombat(); return; }
    if (__vipAutoCombatBusy) return;
    __vipAutoCombat = true; __vipAutoCombatBusy = true; syncVipAutoFightButton();
    try {
        while (__vipAutoCombat && __combatLocked) {
            if (__bfBattle && !__bfBattle.my_turn) {
                await bfSleep(700);
                if (!realtimeConnected()) await loadCombatState();
                continue;
            }
            playSwordSwing('pvePlayerChibi');
            let r;
            try { r = await api('/api/combat/auto-normal', { method: 'POST' }); }
            catch (e) {
                if (/Chưa tới lượt/.test(e.message || '')) { await bfSleep(600); await loadCombatState(); continue; }
                toast(e.message, true); break;
            }
            applyCombatResponse(r);
            if (r?.result?.ended || !r?.battle?.active) break;
            await bfSleep(350);
        }
    } finally {
        __vipAutoCombat = false; __vipAutoCombatBusy = false; syncVipAutoFightButton();
    }
};

// ---------- 6. Điều hướng, realtime, khởi động ----------
const __renderPlayerV104 = renderPlayer;
renderPlayer = function () {
    __renderPlayerV104();
    const nav = $('battlefieldNav');
    if (nav) nav.classList.toggle('hidden', !(player && Number(player.loai_map) === 1));
    // Bị đánh bại / truyền tống làm đổi bản đồ: Chiến Trường đang mở phải đồng bộ lại ngay.
    if (BF.active && BF.ok && player && Number(player.ban_do_hien_tai_id || 0) !== Number(BF.map?.id || 0)) bfReload(false);
};
// V104.1: trình duyệt còn giữ index.html cũ (thiếu trang Chiến Trường) nhưng đã tải game.js mới
// -> tải lại một lần để lấy HTML mới thay vì báo "Chức năng này chưa sẵn sàng".
function bfEnsureFreshHtml() {
    if ($('page-battlefield') && $('ttTeleport') && $('battlePartyBar')) return true;
    let tried = false;
    try { tried = sessionStorage.getItem('tt_v104_html_reload') === '1'; sessionStorage.setItem('tt_v104_html_reload', '1'); } catch (e) { }
    if (!tried) { toast('Đang cập nhật giao diện Chiến Trường...'); setTimeout(() => location.reload(), 400); }
    else toast('Giao diện đang dùng bản cũ trong bộ nhớ đệm. Hãy nhấn Ctrl + F5 (hoặc xóa cache trình duyệt) rồi vào lại.', true);
    return false;
}
bfEnsureFreshHtml();
const __openPageV104 = openPage;
openPage = function (name) {
    if (name === 'battlefield' && !bfEnsureFreshHtml()) return;
    if (name === 'battlefield' && __combatLocked) {
        // Trận Chiến Trường đang mở popup: vẫn cho xem bản đồ phía sau.
        __oldOpenPage('battlefield');
        bfOnShow();
        return;
    }
    __openPageV104(name);
    if (name === 'battlefield' && $('page-battlefield')?.classList.contains('active')) bfOnShow();
    else if (name !== 'battlefield') bfOnHide();
};
const __handleRealtimeEventV104 = handleRealtimeEvent;
handleRealtimeEvent = function (msg) {
    const type = String(msg?.type || '');
    if (type === 'ready') { __handleRealtimeEventV104(msg); if (BF.active && BF.ok) setTimeout(() => bfWsSend({ type: 'bf_join' }), 30); return; }
    if (type === 'bf_players') { if (BF.active && Number(msg.map_id) === Number(BF.map?.id)) bfApplyPlayers(msg.players || []); return; }
    if (type === 'bf_monsters') { if (BF.active && Number(msg.map_id) === Number(BF.map?.id)) bfApplyMonsters(msg.monsters || [], msg.now); return; }
    if (type === 'bf_joined') {
        if (!BF.active) return;
        if (!msg.ok) { bfReload(false); return; }
        if (Number(msg.map_id) === Number(BF.map?.id) && msg.me && Math.hypot(Number(msg.me.x) - BF.me.x, Number(msg.me.y) - BF.me.y) > 200) { BF.me.x = Number(msg.me.x); BF.me.y = Number(msg.me.y); }
        bfApplyPlayers(msg.players || []);
        return;
    }
    if (type === 'bf_correct') { BF.me.x = Number(msg.x); BF.me.y = Number(msg.y); BF.sentX = BF.me.x; BF.sentY = BF.me.y; BF.moveTo = null; return; }
    if (type === 'bf_battle_update') { bfQueueStateRefresh(); return; }
    if (type === 'bf_aggro') { BF.keys.clear(); BF.moveTo = null; BF.pending = null; toast(`⚠️ ${msg.ten || 'Yêu thú'} đã phát hiện bạn!`, true); bfQueueStateRefresh(); return; }
    if (type === 'pvp_challenged') { toast(`⚔️ ${msg.from_name || 'Một đạo hữu'} đã ra tay với bạn trên Chiến Trường!`, true); setTimeout(() => pollPvp(), 0); return; }
    if (type === 'party_invite') { toast(`👥 ${msg.from_name || 'Đạo hữu'} mời bạn gia nhập Tổ Đội. Mở Lịch Luyện hoặc Chiến Trường để trả lời.`); bfLoadParty(); return; }
    if (type === 'party_update') { if (msg.message) toast('👥 ' + msg.message); bfLoadParty(); return; }
    __handleRealtimeEventV104(msg);
};
const __showGameV104 = showGame;
showGame = function () {
    __showGameV104();
    setTimeout(() => { checkTeleportState(); loadCombatState(); bfLoadParty(); }, 500);
};
document.addEventListener('visibilitychange', () => {
    if (!document.hidden && BF.active) bfReload(false);
});

// ===================== V108 · Bảng Thiên Phú (Động Phủ) =====================
let __tp = null, __tpSel = 'dao_co', __tpBusy = false, __tpRealmSeen = '';
// Thu gọn mặc định để tiết kiệm chỗ; mỗi trình duyệt tự nhớ lần cuối đóng hay mở.
let __tpOpen = false;
try { __tpOpen = localStorage.getItem('tt_tp_open') === '1'; } catch (e) { }
function tpApplyOpen() {
    $('tpBody')?.classList.toggle('hidden', !__tpOpen);
    const btn = $('tpToggleBtn');
    if (btn) { btn.textContent = __tpOpen ? 'Thu gọn' : 'Mở bảng'; btn.setAttribute('aria-expanded', String(__tpOpen)); }
}
function tpToggle() {
    __tpOpen = !__tpOpen;
    try { localStorage.setItem('tt_tp_open', __tpOpen ? '1' : '0'); } catch (e) { }
    tpApplyOpen();
}
const TP_CAN_CO = [['cong', 'Công'], ['thu', 'Thủ'], ['huyet', 'Huyết'], ['toc', 'Tốc'], ['van', 'Khí Vận'], ['noi', 'Nội Năng']];
// 5 đạo chiến đấu trước, 2 đạo sinh hoạt sau.
const TP_DAI_DAO = [['chien_the', 'ct'], ['sat_dao', 'sd'], ['ma_dao', 'md'], ['thu_dao', 'td'], ['phat_dao', 'pd'], ['dan_dao', 'dd'], ['khi_dao', 'kd']];
function tpNode(key) { return (__tp?.nodes || []).find(n => n.key === key) || null; }
function tpBranch(key) { return (__tp?.branches || []).find(b => b.key === key) || {}; }
function tpState(n) { return n.rank >= n.max ? 'maxed' : n.rank > 0 ? 'learned' : n.unlocked ? 'open' : 'locked'; }
function tpNodeHtml(key) {
    const n = tpNode(key); if (!n) return '';
    const st = tpState(n), sel = __tpSel === n.key;
    const tag = st === 'locked' && n.realm_name && /^Cần đạt/.test(n.locked_reason || '') ? `<small>${esc(n.realm_name)}</small>` : '';
    return `<button type="button" class="tp-node is-${st}${n.can_learn ? ' can-learn' : ''}${sel ? ' is-sel' : ''}" aria-pressed="${sel}" onclick="tpSelect('${n.key}')">
        <b>${esc(n.name)}</b><span class="tp-rank">${n.rank}/${n.max}</span>${tag}</button>`;
}
function renderThienPhu() {
    const d = __tp, head = $('tpHead'), tree = $('tpTree'), det = $('tpDetail'), ms = $('tpMilestones');
    if (!d || !tree) return;
    tree.removeAttribute('aria-busy');
    const g = d.next_gain;
    const gain = !g ? 'Đã đạt cảnh giới cao nhất.' : g.kind === 'recover' ? 'Đang thấp hơn đỉnh tu vi; tu lại tới đỉnh cũ rồi mới nhận thêm điểm.'
        : g.kind === 'stage' ? `Thăng tầng kế tiếp: <b>+${g.points}</b> điểm` : `Đột phá đại cảnh giới kế tiếp: <b>+${g.points}</b> điểm`;
    const resetWait = Number(d.reset_in || 0);
    head.innerHTML = `<div class="tp-points"><b>${d.points_free}</b><span>điểm còn lại</span></div>
        <div class="tp-meta">Đã dùng ${d.points_spent}/${d.points_total} điểm · Đỉnh tu vi: ${esc(d.peak?.name || '')}<br>${gain}<br>Đại Đạo: ${d.path ? `<b>${esc(d.path.name)}</b>` : 'chưa chọn đường (chỉ được đi một nhánh)'}</div>
        <div class="tp-head-actions"><button type="button" class="ghost small" ${d.points_spent && !resetWait ? '' : 'disabled'} title="${resetWait ? `Còn ${Math.ceil(resetWait / 3600)} giờ mới tẩy lại được` : 'Hoàn lại toàn bộ điểm, 24 giờ một lần'}" onclick="tpReset()">Tẩy điểm</button>
        <button type="button" id="tpToggleBtn" class="gold small" aria-controls="tpBody" onclick="tpToggle()"></button></div>`;
    tpApplyOpen();
    const canCo = TP_CAN_CO.map(([b, name]) => `<div class="tp-col"><div class="tp-col-name">${name}</div>${tpNodeHtml(b + '_1')}${tpNodeHtml(b + '_2')}</div>`).join('');
    const daiDao = TP_DAI_DAO.map(([b, p]) => {
        const br = tpBranch(b), closed = d.path && d.path.key !== b;
        return `<div class="tp-col tp-col-major${closed ? ' is-closed' : ''}${d.path?.key === b ? ' is-chosen' : ''}"><div class="tp-col-name">${esc(br.name || b)}</div><p class="tp-col-desc">${esc(br.desc || '')}</p>${[1, 2, 3, 4].map(i => tpNodeHtml(`${p}_${i}`)).join('')}</div>`;
    }).join('');
    tree.innerHTML = `<div class="tp-root">${tpNodeHtml('dao_co')}</div>
        <h4 class="tp-sec">Căn Cơ</h4><div class="tp-grid tp-grid-6">${canCo}</div>
        <h4 class="tp-sec">Đại Đạo</h4><div class="tp-grid tp-grid-dd">${daiDao}</div>
        <div class="tp-root tp-final">${tpNodeHtml('van_dao')}</div>`;
    const n = tpNode(__tpSel) || tpNode('dao_co');
    if (n && det) {
        const br = tpBranch(n.branch);
        det.innerHTML = `<h4>${esc(n.name)}</h4>
            <p class="muted">${esc(br.name || '')} · Bậc ${n.rank}/${n.max} · ${n.cost} điểm mỗi bậc · mở từ ${esc(n.realm_name || '')}</p>
            <p>Mỗi bậc: <b>${esc(n.effect_text)}</b></p>
            ${n.current_text ? `<p>Đang nhận: <b>${esc(n.current_text)}</b></p>` : ''}
            ${n.skill ? `<p class="tp-skill">✦ Kỹ năng <b>${esc(n.skill.name)}</b>${n.skill.power ? ` · sức mạnh ${Math.round(n.skill.power * 100)}%` : ''}<br><small>${esc(n.skill.desc)}</small></p>` : ''}
            ${n.key === 'van_dao' && d.muon_dao?.unlocked ? `<div class="tp-muon"><p class="muted">Mượn Đạo — chọn kỹ năng bậc 2 của nhánh khác:</p>${d.muon_dao.options.map(o => `<button type="button" class="ghost small${d.muon_dao.current === o.branch ? ' is-sel' : ''}" title="${esc(o.desc)}" onclick="tpMuonDao('${o.branch}')">${esc(o.branch_name)} · ${esc(o.skill)}</button>`).join(' ')}</div>` : ''}
            ${n.unlocked ? '' : `<p class="tp-lock">${esc(n.locked_reason)}</p>`}
            ${tpIsPathPick(n) ? `<p class="tp-warn">Học ô này là chọn đường ${esc(br.name || '')}; ba nhánh Đại Đạo còn lại sẽ bị khóa cho tới khi tẩy điểm.</p>` : ''}
            <div class="actions"><button type="button" class="gold" ${n.can_learn && !__tpBusy ? '' : 'disabled'} onclick="tpLearn('${n.key}')">${n.rank >= n.max ? 'Đã tối đa' : `Lĩnh ngộ (${n.cost} điểm)`}</button></div>
            ${d.totals_text ? `<p class="tp-total">Tổng Thiên Phú: ${esc(d.totals_text)}</p>` : ''}`;
    }
    if (ms) ms.innerHTML = (d.milestones || []).map(m => `<li class="${m.reached ? 'is-reached' : ''}"><b>${esc(m.title)}</b> · ${esc(m.text)}</li>`).join('');
}
async function loadThienPhu() {
    if (!$('tpTree')) return;
    try { __tp = await api('/api/thien-phu'); renderThienPhu(); }
    catch (e) { $('tpTree').innerHTML = `<p class="muted">Không tải được Thiên Phú: ${esc(e.message)}</p>`; }
}
function tpSelect(key) { __tpSel = key; renderThienPhu(); }
// Ô đầu tiên của một nhánh Đại Đạo khi chưa chọn đường nào: học là khóa ba nhánh còn lại.
function tpIsPathPick(n) { return !!(n && !__tp?.path && n.tier === 1 && n.rank === 0 && tpBranch(n.branch).group === 'dai_dao'); }
async function tpLearn(key) {
    if (__tpBusy) return;
    const n = tpNode(key);
    if (tpIsPathPick(n) && !confirm(`Chọn đường ${tpBranch(n.branch).name || ''}? Ba nhánh Đại Đạo còn lại sẽ bị khóa cho tới khi tẩy điểm (24 giờ một lần).`)) return;
    __tpBusy = true;
    try {
        const r = await api('/api/thien-phu/hoc', { method: 'POST', body: JSON.stringify({ key }) });
        __tp = r.thien_phu; if (r.player) { player = r.player; renderPlayer(); }
        toast(r.message);
    } catch (e) { toast(e.message, true); }
    finally { __tpBusy = false; renderThienPhu(); }
}
async function tpMuonDao(branch) {
    try {
        const r = await api('/api/thien-phu/muon-dao', { method: 'POST', body: JSON.stringify({ branch }) });
        __tp = r.thien_phu; toast(r.message); renderThienPhu();
    } catch (e) { toast(e.message, true); }
}
async function tpReset() {
    if (!confirm('Tẩy toàn bộ Thiên Phú và hoàn lại điểm? Mỗi 24 giờ chỉ tẩy được một lần.')) return;
    try {
        const r = await api('/api/thien-phu/tay', { method: 'POST' });
        __tp = r.thien_phu; if (r.player) { player = r.player; renderPlayer(); }
        toast(r.message); renderThienPhu();
    } catch (e) { toast(e.message, true); }
}
window.tpMuonDao = tpMuonDao; window.tpSelect = tpSelect; window.tpLearn = tpLearn; window.tpReset = tpReset; window.tpToggle = tpToggle;
const __openPageV108 = openPage;
openPage = function (name) {
    __openPageV108(name);
    if (name === 'cultivate') loadThienPhu();
};
const __renderPlayerV108 = renderPlayer;
renderPlayer = function () {
    __renderPlayerV108();
    // Thăng tầng / đột phá xong thì nạp lại điểm Thiên Phú nếu đang xem Động Phủ.
    const key = player ? String(player.canh_gioi || '') : '';
    if (key && key !== __tpRealmSeen) {
        const first = !__tpRealmSeen;
        __tpRealmSeen = key;
        if (first || $('page-cultivate')?.classList.contains('active')) loadThienPhu();
    }
};

// ===================== V108 · Yêu thú lao vào đánh người chơi =====================
let __pveSeenLogs = [];
// Dòng mới so với lần trước; log trên server giữ tối đa 100 dòng nên so theo phần trùng khớp cuối/đầu.
function bfNewLogLines(prev, next) {
    if (!prev.length) return next.slice();
    for (let o = 0; o < prev.length; o++) {
        const n = prev.length - o;
        if (n > next.length) continue;
        let same = true;
        for (let i = 0; i < n; i++) if (prev[o + i] !== next[i]) { same = false; break; }
        if (same) return next.slice(n);
    }
    return next.slice(-3);
}
function playMonsterStrikes(lines, fresh) {
    const hits = lines.filter(l => /^👹 .+ (gây|thi triển)/.test(String(l || '')));
    if (!hits.length) return;
    const cfg = ttSettings();
    const k = cfg.speed === 2 ? 0.5 : 1;
    // Chờ đòn của người chơi bật về xong rồi yêu thú mới lao lên; mở lại trận giữa chừng thì chỉ diễn đòn cuối.
    const list = fresh ? hits.slice(-1) : hits.slice(-2);
    const start = Math.max(0, __pvePlayerAnimUntil - performance.now()) + 160 * k;
    list.forEach((line, i) => {
        const skill = /thi triển/.test(line);
        setTimeout(() => {
            if (!__combatLocked) return;
            playBattleImpact('pveEnemyChibi', skill ? 'skill' : 'attack');
            const target = $('pvePlayerFighter');
            if (target && !cfg.skipAnim) {
                setTimeout(() => {
                    restartBattleEffect(target, ['battle-claw']);
                    rememberBattleImpactTimer('claw:pve', setTimeout(() => target.classList.remove('battle-claw'), 520));
                }, (skill ? 315 : 265) * k);
            }
        }, start + i * (skill ? 1050 : 900) * k);
    });
}
const __renderBattleV108 = renderBattle;
renderBattle = function (b) {
    __renderBattleV108(b);
    if (!b?.active) { __pveSeenLogs = []; return; }
    const logs = Array.isArray(b.logs) ? b.logs.map(String) : [];
    const fresh = !__pveSeenLogs.length;
    const added = bfNewLogLines(__pveSeenLogs, logs);
    __pveSeenLogs = logs;
    if (added.length) playMonsterStrikes(added, fresh && logs.length > 6);
};

// ===================== V108 · Nút Tra cứu dữ liệu (Google Sheet) =====================
// Link lấy từ server (biến môi trường TRA_CUU_URL) để đổi link không cần sửa code; chưa có link thì ẩn nút.
async function ttLoadTraCuu() {
    try {
        const r = await api('/api/tra-cuu');
        const url = String(r?.url || '');
        for (const id of ['ttTraCuuMenu', 'ttTraCuuBtn']) {
            const a = $(id); if (!a) continue;
            if (url) { a.href = url; a.classList.remove('hidden'); } else a.classList.add('hidden');
        }
    } catch (e) { }
}
const __showGameV108 = showGame;
showGame = function () {
    __showGameV108();
    setTimeout(ttLoadTraCuu, 1500);
};

// ===================== V120 · Bảo hộ tân thủ =====================
// Nhãn trên thanh trên cùng khi nhân vật còn được bảo hộ (không bị cướp khi thua Đối Chiến, Động Phủ không bị đột kích).
const __renderPlayerBaoHo = renderPlayer;
renderPlayer = function () {
    __renderPlayerBaoHo();
    const chip = $('baoHoChip'), b = player?.bao_ho_tan_thu;
    if (!chip) return;
    if (!b?.active) { chip.classList.add('hidden'); return; }
    const s = Number(b.remaining || 0), d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600);
    chip.textContent = `🛡 Bảo hộ tân thủ · ${d ? d + ' ngày ' : ''}${h} giờ`;
    chip.title = `Đang được Bảo hộ tân thủ: thua Đối Chiến không bị cướp, Động Phủ không bị đột kích, chỉ gặp đối thủ cũng đang được bảo hộ. `
        + `Hết khi đủ thời gian hoặc khi đạt ${b.canh_gioi_ket_thuc || 'cảnh giới cao hơn'}, tùy điều kiện nào đến trước.`;
    chip.classList.remove('hidden');
};

// ===================== V121–V122 · Chợ Đen, Ngân Hàng, phạt tử vong =====================
const v121Fmt = n => Number(n || 0).toLocaleString('vi-VN');
function v121Grid(html) { const g = $('shopGrid'); if (g) g.innerHTML = html; }
const v121Time = t => new Date(Number(t || 0) * 1000).toLocaleString('vi-VN', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' });

// Bộ lọc giống balo (Giới Chỉ), bỏ nhóm Tiền vì tiền tệ không bán ở Chợ Đen.
const CHO_DEN_CATS = [{ key: 'all', label: '🗂️ Tất cả' }, ...INVENTORY_CATEGORIES.filter(c => c.key !== 'tien')];
let __choDenCat = 'all', __choDenData = null;
const choDenInCat = x => __choDenCat === 'all' || inventoryCategoryOf({ type: x.type, ten: x.ten }) === __choDenCat;
function choDenTabs(rows, onPick) {
    return `<div class="inventory-tabs cho-den-tabs" role="tablist">${CHO_DEN_CATS.map(c => {
        const n = c.key === 'all' ? rows.length : rows.filter(x => inventoryCategoryOf({ type: x.type, ten: x.ten }) === c.key).length;
        return `<button type="button" class="inventory-tab ${__choDenCat === c.key ? 'active' : ''}" role="tab" aria-selected="${__choDenCat === c.key}" onclick="${onPick}('${c.key}')">${c.label}<span>${n}</span></button>`;
    }).join('')}</div>`;
}
function choDenPrice(x) {
    const lt = x.tien_te !== 900001 ? `<small>≈ ${v121Fmt(x.gia_quy_doi)} Linh Thạch</small>` : '';
    return `<strong>${v121Fmt(x.gia)} ${alchemyEsc(x.tien_te_ten || 'LT')}${lt}</strong>`;
}
function choDenLock(d) {
    return d.duoc_giao_dich ? '' : '<div class="cho-den-lock">🔒 Tài khoản của bạn chưa được mở quyền giao dịch ở Chợ Đen (vẫn xem được hàng). Hãy liên hệ quản trị viên.</div>';
}
function choDenWallet(d) {
    return (d.tien_te || []).map(t => `${alchemyEsc(t.ten)} <b>${v121Fmt(t.trong_tui)}</b>`).join(' · ');
}

async function renderChoDen(tim = '') {
    try {
        const d = __choDenData = await api('/api/cho-den?tim=' + encodeURIComponent(tim));
        const rows = (d.rao_ban || []).filter(choDenInCat).map(x => `<div class="cho-den-row">
            <div><b>${alchemyEsc(x.ten)}</b>${x.so_luong > 1 ? ` ×${v121Fmt(x.so_luong)}` : ''}<small>Giá tham chiếu ${v121Fmt(x.gia_tham_chieu)} Linh Thạch</small></div>
            ${choDenPrice(x)}
            <div class="cho-den-actions"><button class="ghost small" title="Lịch sử giá món này" onclick="choDenItemHistory(${Number(x.id_vp)},'${alchemyEsc(x.ten).replace(/'/g, '&#39;')}')">📜</button>
            ${x.cua_toi ? `<button class="ghost small" onclick="choDenHuy(${Number(x.id)})">Thu hồi</button>`
                        : `<button class="gold small" ${d.duoc_giao_dich ? '' : 'disabled'} onclick="choDenMua(${Number(x.id)},'${v121Fmt(x.gia)} ${alchemyEsc(x.tien_te_ten)}')">Mua</button>`}</div>
        </div>`).join('');
        v121Grid(`<div class="cho-den">${choDenLock(d)}
            <p class="muted">Đạo hữu tự treo giá. Người bán nhận ${100 - Number(d.phi_percent)}%, ${v121Fmt(d.phi_percent)}% là phí Chợ Đen. Món treo bằng Linh Thạch / Thánh Tinh / Thánh Tinh Nguyên trả gộp được các loại này như shop Thành Trì; món treo bằng Nguyên Tinh phải trả đúng Nguyên Tinh.</p>
            <p class="cho-den-wallet">${choDenWallet(d)}</p>
            <div class="cho-den-search"><input id="choDenTim" placeholder="Tìm theo tên vật phẩm" value="${alchemyEsc(tim)}" onkeydown="if(event.key==='Enter')renderChoDen(this.value)"><button class="blue small" onclick="renderChoDen($('choDenTim').value)">Tìm</button></div>
            ${choDenTabs(d.rao_ban || [], 'choDenPickBuy')}
            <div class="cho-den-list">${rows || '<p class="muted">Không có món hàng nào trong mục này.</p>'}</div>
            <div id="choDenItemHist"></div></div>`);
    } catch (e) { toast(e.message, true); }
}
function choDenPickBuy(cat) { __choDenCat = cat; renderChoDen($('choDenTim')?.value || ''); }

async function renderChoDenBan() {
    try {
        const d = __choDenData = await api('/api/cho-den');
        const mine = (d.cua_toi || []).map(x => `<div class="cho-den-row"><div><b>${alchemyEsc(x.ten)}</b>${x.so_luong > 1 ? ` ×${v121Fmt(x.so_luong)}` : ''}</div>${choDenPrice(x)}<div class="cho-den-actions"><button class="ghost small" onclick="choDenHuy(${Number(x.id)},true)">Thu hồi</button></div></div>`).join('');
        const items = (d.tui_do || []).filter(choDenInCat);
        const opts = items.map(x => `<option value="${alchemyEsc(x.vp_key)}" data-ref="${Number(x.gia_tham_chieu)}" data-qty="${Number(x.so_luong)}" data-stack="${x.cho_phep_stack ? 1 : 0}">${alchemyEsc(x.ten)} ×${v121Fmt(x.so_luong)}</option>`).join('');
        const curOpts = (d.tien_te || []).map(t => `<option value="${Number(t.vp_id)}" data-rate="${Number(t.gia_tri)}">${alchemyEsc(t.ten)}</option>`).join('');
        v121Grid(`<div class="cho-den">${choDenLock(d)}
            <p class="muted">Giá treo từ ${v121Fmt(d.gia_toi_thieu_percent)}% đến ${v121Fmt(d.gia_toi_da_lan)} lần giá tham chiếu (quy đổi theo loại tiền). Bán được bạn nhận ${100 - Number(d.phi_percent)}% bằng đúng loại tiền đã treo. Tối đa ${v121Fmt(d.toi_da_rao)} món cùng lúc.</p>
            ${choDenTabs(d.tui_do || [], 'choDenPickSell')}
            ${opts ? `<div class="cho-den-form">
                <label>Vật phẩm<select id="choDenItem" onchange="choDenGoiY(true)">${opts}</select></label>
                <label>Số lượng<input id="choDenQty" type="number" min="1" value="1" oninput="choDenGoiY(true)"></label>
                <label>Loại tiền<select id="choDenTien" onchange="choDenGoiY(true)">${curOpts}</select></label>
                <label>Giá<input id="choDenGia" type="number" min="1" oninput="choDenGoiY(false)"></label>
                <small id="choDenHint" class="muted"></small>
                <button class="gold" ${d.duoc_giao_dich ? '' : 'disabled'} onclick="choDenRao()">Treo bán</button></div>` : '<p class="muted">Không có vật phẩm nào trong mục này có thể treo bán.</p>'}
            <div class="the-chat-subsection-title">Hàng đang treo của bạn</div>
            <div class="cho-den-list">${mine || '<p class="muted">Chưa treo món nào.</p>'}</div></div>`);
        choDenGoiY(true);
    } catch (e) { toast(e.message, true); }
}
function choDenPickSell(cat) { __choDenCat = cat; renderChoDenBan(); }
function choDenGoiY(resetPrice) {
    const sel = $('choDenItem'), d = __choDenData; if (!sel || !d) return;
    const o = sel.selectedOptions[0], qtyEl = $('choDenQty'), tienEl = $('choDenTien');
    const maxQ = Number(o.dataset.qty || 1), stack = o.dataset.stack === '1';
    qtyEl.max = stack ? maxQ : 1; if (!stack) qtyEl.value = 1;
    const q = Math.max(1, Math.min(maxQ, Number(qtyEl.value || 1)));
    const rate = Number(tienEl.selectedOptions[0].dataset.rate || 1), ten = tienEl.selectedOptions[0].textContent;
    const ref = Number(o.dataset.ref) * q;
    const lo = Math.max(1, Math.ceil(ref * Number(d.gia_toi_thieu_percent) / 100 / rate));
    const hi = Math.max(lo, Math.floor(ref * Number(d.gia_toi_da_lan) / rate));
    const gia = $('choDenGia'); gia.min = lo; gia.max = hi;
    if (resetPrice) gia.value = Math.min(hi, Math.max(lo, Math.round(ref / rate)));
    const v = Number(gia.value || 0), bad = v < lo || v > hi;
    $('choDenHint').innerHTML = `Giá tham chiếu ${v121Fmt(ref)} Linh Thạch · được treo từ <b>${v121Fmt(lo)}</b> đến <b>${v121Fmt(hi)}</b> ${alchemyEsc(ten)}`
        + (bad ? ' · <span class="cho-den-bad">giá đang ngoài khoảng cho phép</span>' : ` · nhận về ${v121Fmt(v - Math.ceil(v * Number(d.phi_percent) / 100))} ${alchemyEsc(ten)}`);
}
async function choDenRao() {
    const vp_key = $('choDenItem')?.value, so_luong = Number($('choDenQty')?.value || 1), gia = Number($('choDenGia')?.value || 0), tien_te = Number($('choDenTien')?.value || 900001);
    try { const r = await api('/api/cho-den/rao-ban', { method: 'POST', body: JSON.stringify({ vp_key, so_luong, gia, tien_te }) }); toast(r.message); if (r.player) { player = r.player; renderPlayer(); } renderChoDenBan(); }
    catch (e) { toast(e.message, true); }
}
async function choDenMua(id, giaText) {
    if (!confirm(`Mua món này với giá ${giaText}?`)) return;
    try { const r = await api('/api/cho-den/mua', { method: 'POST', body: JSON.stringify({ id }) }); toast(r.message); if (r.player) { player = r.player; renderPlayer(); } renderChoDen($('choDenTim')?.value || ''); }
    catch (e) { toast(e.message, true); renderChoDen($('choDenTim')?.value || ''); }
}
async function choDenHuy(id, fromSell) {
    try { const r = await api('/api/cho-den/huy', { method: 'POST', body: JSON.stringify({ id }) }); toast(r.message); fromSell ? renderChoDenBan() : renderChoDen($('choDenTim')?.value || ''); }
    catch (e) { toast(e.message, true); }
}

function choDenHistRows(rows, mine) {
    if (!rows.length) return '<p class="muted">Chưa có giao dịch nào.</p>';
    return `<div class="cho-den-hist">${rows.map(h => `<div class="cho-den-hist-row">
        <span>${v121Time(h.luc)}</span>
        <b>${alchemyEsc(h.ten)}${h.so_luong > 1 ? ` ×${v121Fmt(h.so_luong)}` : ''}</b>
        <span>${v121Fmt(h.gia)} ${alchemyEsc(h.tien_te_ten)}${h.tien_te !== 900001 ? ` <small>(≈ ${v121Fmt(h.gia_quy_doi)} LT)</small>` : ''}</span>
        ${mine ? `<span class="cho-den-role ${h.vai_tro}">${h.vai_tro === 'ban' ? `Bán · phí ${v121Fmt(h.phi)}` : 'Mua'}</span>` : ''}</div>`).join('')}</div>`;
}
async function choDenItemHistory(idVp, ten) {
    const box = $('choDenItemHist'); if (!box) return;
    try {
        const d = await api('/api/cho-den/lich-su?id_vp=' + Number(idVp));
        box.innerHTML = `<div class="the-chat-subsection-title">📜 Lịch sử giá: ${ten}</div>${choDenHistRows(d.vat_pham || [], false)}`;
        box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    } catch (e) { toast(e.message, true); }
}
async function renderChoDenLichSu() {
    try {
        const d = await api('/api/cho-den/lich-su');
        v121Grid(`<div class="cho-den">
            <div class="the-chat-subsection-title">Giao dịch của bạn</div>${choDenHistRows(d.cua_toi || [], true)}
            <div class="the-chat-subsection-title">Giao dịch gần đây trên Chợ Đen</div>${choDenHistRows(d.gan_day || [], false)}</div>`);
    } catch (e) { toast(e.message, true); }
}

async function renderNganHang() {
    try {
        const d = await api('/api/ngan-hang');
        const rows = (d.tien_te || []).map(x => {
            const wait = Number(x.rut_duoc_sau || 0), m = Math.ceil(wait / 60);
            return `<div class="ngan-hang-row">
            <div><b>${alchemyEsc(x.ten)}</b><small>Trong túi ${v121Fmt(x.trong_tui)} · Đã gửi ${v121Fmt(x.so_du)}${wait > 0 ? ` · <span class="cho-den-bad">rút được sau ${m} phút</span>` : ''}</small></div>
            <input id="nh-${Number(x.vp_id)}" type="number" min="1" placeholder="Số lượng">
            <button class="blue small" onclick="nganHang('gui',${Number(x.vp_id)})">Gửi</button>
            <button class="gold small" ${wait > 0 ? `disabled title="Vừa gửi, chờ ${m} phút"` : ''} onclick="nganHang('rut',${Number(x.vp_id)})">Rút</button></div>`;
        }).join('');
        const hist = (d.lich_su || []).map(h => `<li>${h.loai === 'gui' ? 'Gửi' : 'Rút'} ${v121Fmt(h.so_luong)} ${alchemyEsc(h.ten || '')}${h.phi ? ` · phí ${v121Fmt(h.phi)}` : ''}</li>`).join('');
        v121Grid(`<div class="ngan-hang">
            <p class="muted">Gửi mọi loại tiền, không giới hạn. Tiền gửi không bị cướp khi thua Đối Chiến, bị Đột Kích hay khi tử trận. Rút ra mất phí ${v121Fmt(d.phi_rut_percent)}%; sau mỗi lần gửi phải chờ ${v121Fmt(d.cho_rut_phut)} phút mới rút được loại tiền đó.</p>
            ${rows}<div class="the-chat-subsection-title">Giao dịch gần đây</div><ul class="ngan-hang-hist">${hist || '<li class="muted">Chưa có giao dịch.</li>'}</ul></div>`);
    } catch (e) { toast(e.message, true); }
}
async function nganHang(loai, vp_id) {
    const so_luong = Number($('nh-' + vp_id)?.value || 0);
    if (!so_luong) return toast('Hãy nhập số lượng.', true);
    try { const r = await api('/api/ngan-hang/' + loai, { method: 'POST', body: JSON.stringify({ vp_id, so_luong }) }); toast(r.message); if (r.player) { player = r.player; renderPlayer(); } renderNganHang(); }
    catch (e) { toast(e.message, true); }
}
Object.assign(window, { renderChoDen, renderChoDenBan, renderChoDenLichSu, choDenPickBuy, choDenPickSell, choDenGoiY, choDenRao, choDenMua, choDenHuy, choDenItemHistory, renderNganHang, nganHang });

// Nhãn phạt tử vong trên thanh trên cùng.
const __renderPlayerTuVong = renderPlayer;
renderPlayer = function () {
    __renderPlayerTuVong();
    const chip = $('phatTuVongChip'), s = player?.phat_tu_vong;
    if (!chip) return;
    if (!s?.active) { chip.classList.add('hidden'); return; }
    const m = Math.max(1, Math.ceil(Number(s.remaining || 0) / 60));
    chip.textContent = s.cam_chien_dau ? `☠️ Cấm chiến đấu · ${m} phút` : `☠️ ${s.ten} · chỉ số -${Math.round(Number(s.giam) * 100)}% · ${m} phút`;
    chip.title = `Tử vong ${s.so_lan_5h} lần trong 5 giờ. 3 lần: chỉ số -10% trong 1 giờ; 6 lần: -40%; 9 lần: không thể chiến đấu trong 1 giờ.`;
    chip.classList.remove('hidden');
};

/* Động Phủ: thanh nút nhỏ, mỗi lần chỉ hiện một mục */
function dpTab(name) {
    const page = document.getElementById('page-cultivate');
    if (!page) return;
    const valid = [...page.querySelectorAll('.dp-tab')].map(b => b.dataset.dpTab);
    if (!valid.includes(name)) name = 'tuluyen';
    page.dataset.tab = name;
    page.querySelectorAll('.dp-tab').forEach(b => b.classList.toggle('active', b.dataset.dpTab === name));
    try { localStorage.setItem('tt_dp_tab', name); } catch (e) { }
}
(function () {
    let saved = 'tuluyen';
    try { saved = localStorage.getItem('tt_dp_tab') || 'tuluyen'; } catch (e) { }
    dpTab(saved);
})();
