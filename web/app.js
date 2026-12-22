const $ = (id) => document.getElementById(id);
let savedConfig = {};
let outputItems = [];
let currentFilter = 'all';
let currentMode = 'auto';
let currentJobId = null;
let pollingHandle = null;
let systemInfo = null;
let activeCropRegion = 'top';
let cropPointerAction = null;
let forceDrawCropRegion = false;
let cropPreviewUrl = null;
let cropPreviewAspect = 16 / 9;
let cropPreviewAnimation = null;
let sourcePreviewTimer = null;
let sourcePreviewRequestId = 0;
let sourcePreviewSampleIndex = 0;
let sourcePreviewData = null;
const CROP_REGION_DEFAULTS = {
  top: { x: 0.28, y: 0.02, w: 0.44, h: 0.45 },
  bottom: { x: 0.22, y: 0.05, w: 0.56, h: 0.90 }
};
let cropRegions = structuredCloneSafe(CROP_REGION_DEFAULTS);
let cropRegionMode = 'both';

const DEFAULTS = {
  creator: 'auto', num_clips: 2, clip_duration_seconds: 35, layout_template: 'auto',
  layout_settings: { crop_top_pct: 0, crop_bottom_pct: 0, crop_left_pct: 0, crop_right_pct: 0, focus_x: 50, focus_y: 50, top_region: CROP_REGION_DEFAULTS.top, bottom_region: CROP_REGION_DEFAULTS.bottom, split_ratio_pct: 50 },
  platforms: { youtube_shorts: true, youtube_shorts_fullblur: false, instagram_reels: false, tiktok: false, youtube_widescreen: false },
  audio_language: 'hi',
  captions: { enabled: true, position: 'between_split', font_size: 56, language: 'auto', model: 'small', device: 'cpu', compute_type: 'int8', beam_size: 1, word_level: true, words_per_line: 3, export_srt: true, auto_emojis: false },
  progress_bar: { enabled: true, height_pixels: 12 },
  styling: { header_title: '', sub_header: '', hide_header: false },
  thumbnail: { enabled: true, at_second: 5 },
  color_grading: { enabled: false, preset: 'vibrant' },
  zoom_effect: { enabled: false, intensity: 1.05 },
  subscribe_outro: { enabled: false, duration_seconds: 3, text: 'SUBSCRIBE FOR MORE!', color: '#FF1744' },
  background_music: { enabled: false, file: 'music/background.mp3', volume: 0.15 },
  audio_normalize: { enabled: true },
  audio_sync: { enabled: false, offset_ms: 0 },
  speed_ramp: { enabled: false, slow_factor: 0.75, slow_duration_seconds: 3 },
  preview_gif: { enabled: false, duration_seconds: 4, fps: 12 },
  video_outro: { enabled: true },
  branding: { enabled: true, logo_path: 'assets/logo.png' },
  smart_hook: { enabled: true, text: '🔥 WAIT FOR THIS...', duration_seconds: 2.5 },
  watermark: { enabled: false, youtube_channel: '', instagram_id: '', position: 'bottom_right', appear_at_second: 2, disappear_at_second: -3, font_size: 28, opacity: 0.85 },
  youtube_auth: { mode: 'none', cookies_file: 'cookies.txt', browser: 'firefox' },
  clip_history: { enabled: true }
};

function deepMerge(base, extra) {
  const result = structuredCloneSafe(base || {});
  Object.entries(extra || {}).forEach(([key, value]) => {
    if (value && typeof value === 'object' && !Array.isArray(value) && result[key] && typeof result[key] === 'object') result[key] = deepMerge(result[key], value);
    else result[key] = value;
  });
  return result;
}
function structuredCloneSafe(value) { return JSON.parse(JSON.stringify(value)); }
function esc(value) { return String(value ?? '').replace(/[&<>"']/g, (ch) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch])); }
function setInput(id, value) { const el = $(id); if (!el || value === undefined || value === null) return; if (el.type === 'checkbox') el.checked = Boolean(value); else el.value = String(value); }
function getInput(id) { const el = $(id); return el ? (el.type === 'checkbox' ? el.checked : el.value) : undefined; }
function updateEditorReadouts() {
  ['crop-top','crop-bottom','crop-left','crop-right','focus-x','focus-y'].forEach(id => {
    const output = $(`${id}-value`);
    if (output) output.textContent = `${Number(getInput(id) || 0)}%`;
  });
  const syncOutput = $('audio-sync-offset-value');
  if (syncOutput) {
    const value = Number(getInput('audio-sync-offset') || 0);
    const sign = value < 0 ? '−' : value > 0 ? '+' : '';
    const action = value < 0 ? `advance ${Math.abs(value / 1000).toFixed(2)} s` : value > 0 ? `delay ${(value / 1000).toFixed(2)} s` : 'no adjustment';
    syncOutput.textContent = `${sign}${Math.abs(value).toLocaleString()} ms · ${action}`;
  }
  const focusControls = $('crop-focus-controls');
  if (focusControls) focusControls.classList.toggle('hidden', getInput('layout') !== 'crop_fill');
  const splitMode = getInput('layout') === 'streamer_split';
  const dualMode = getInput('layout') === 'dual_region_split';
  const pipMode = getInput('layout') === 'floating_pip';
  ['crop-top','crop-bottom','crop-left','crop-right'].forEach(id => { $(id).disabled = splitMode || dualMode || pipMode; });
  const compatibilityNote = $('layout-compat-note');
  if (compatibilityNote) compatibilityNote.classList.toggle('hidden', !splitMode);
  const edgeControls = $('manual-edge-crop-controls');
  if (edgeControls) edgeControls.classList.toggle('hidden', splitMode || dualMode || pipMode);
  const dualEditor = $('dual-region-editor');
  if (dualEditor) dualEditor.classList.toggle('hidden', !dualMode && !pipMode);
  const splitRatioOutput = $('split-ratio-value');
  if (splitRatioOutput) splitRatioOutput.textContent = `${Number(getInput('split-ratio') || 50)}%`;
  renderCropRegions();
}
function setStatus(message, ok = true) {
  const pill = $('system-pill');
  if (!pill) return;
  pill.innerHTML = `<span class="status-dot" style="background:${ok ? '#70d8b0' : '#e7aa76'}"></span><span>${esc(message)}</span>`;
}
function notify(message, isError = false) {
  const box = $('form-error');
  box.textContent = message;
  box.classList.remove('hidden');
  box.style.color = isError ? '#ffb1b6' : '#a9e6c9';
  box.style.background = isError ? '#3a2029' : '#19352f';
  box.style.borderColor = isError ? '#63313d' : '#315c4e';
  window.setTimeout(() => box.classList.add('hidden'), 6500);
}

function navigate(view) {
  document.querySelectorAll('.view').forEach(el => el.classList.toggle('active', el.id === `view-${view}`));
  document.querySelectorAll('.nav-item[data-view]').forEach(el => el.classList.toggle('active', el.dataset.view === view));
  const label = ({create:'Create clips', library:'Media library', history:'Job history', settings:'Settings'})[view] || 'Create clips';
  $('breadcrumb-current').textContent = label;
  if (view === 'library') loadOutputs();
  if (view === 'history') loadHistory();
  if (view === 'settings') renderEnvironment();
}

document.querySelectorAll('.nav-item[data-view]').forEach(button => button.addEventListener('click', () => navigate(button.dataset.view)));
document.querySelectorAll('[data-go]').forEach(button => button.addEventListener('click', () => navigate(button.dataset.go)));

function applyConfig(config) {
  savedConfig = deepMerge(DEFAULTS, config || {});
  const configuredUrls = [savedConfig.url, ...(savedConfig.urls || [])].filter(Boolean);
  setInput('video-urls', configuredUrls.join('\n'));
  const storedFontSize = Number(savedConfig.captions?.font_size || 56);
  setInput('num-clips', savedConfig.num_clips);
  setInput('clip-duration', savedConfig.clip_duration_seconds);
  setInput('creator', savedConfig.creator || 'auto');
  setInput('layout', savedConfig.layout_template || 'auto');
  setInput('crop-top', savedConfig.layout_settings?.crop_top_pct ?? 0);
  setInput('crop-bottom', savedConfig.layout_settings?.crop_bottom_pct ?? 0);
  setInput('crop-left', savedConfig.layout_settings?.crop_left_pct ?? 0);
  setInput('crop-right', savedConfig.layout_settings?.crop_right_pct ?? 0);
  setInput('focus-x', savedConfig.layout_settings?.focus_x ?? 50);
  setInput('focus-y', savedConfig.layout_settings?.focus_y ?? 50);
  setInput('split-ratio', savedConfig.layout_settings?.split_ratio_pct ?? 50);
  cropRegions = {
    top: normalizeCropRegion(savedConfig.layout_settings?.top_region, CROP_REGION_DEFAULTS.top),
    bottom: normalizeCropRegion(savedConfig.layout_settings?.bottom_region, CROP_REGION_DEFAULTS.bottom)
  };
  const storedRegionMode = savedConfig.layout_settings?.region_mode || 'both';
  const uiMode = storedRegionMode === 'top_only' ? 'top' : (storedRegionMode === 'bottom_only' ? 'bottom' : 'both');
  setInput('crop-fill-panel', savedConfig.layout_settings?.crop_fit_mode !== 'contain');
  setCropRegionMode(uiMode, true);
  renderCropRegions();
  setInput('audio-sync-enabled', Boolean(savedConfig.audio_sync?.enabled));
  setInput('audio-sync-offset', savedConfig.audio_sync?.offset_ms ?? 0);
  setInput('header-title', savedConfig.styling?.header_title || '');
  setInput('sub-header', savedConfig.styling?.sub_header || '');
  setInput('hide-header-pill', Boolean(savedConfig.styling?.hide_header));
  setInput('platform-youtube', savedConfig.platforms?.youtube_shorts !== false);
  setInput('platform-shorts-blur', Boolean(savedConfig.platforms?.youtube_shorts_fullblur));
  setInput('platform-wide', Boolean(savedConfig.platforms?.youtube_widescreen));
  setInput('audio-language', savedConfig.audio_language || savedConfig.captions?.audio_language || 'hi');
  setInput('captions-enabled', savedConfig.captions?.enabled);
  setInput('caption-position', savedConfig.captions?.position || 'between_split');
  setInput('caption-language', savedConfig.captions?.language || 'auto');
  setInput('caption-model', savedConfig.captions?.model || 'small');
  setInput('caption-size', [44, 52, 56, 64].includes(storedFontSize) ? storedFontSize : (storedFontSize < 48 ? 44 : storedFontSize < 54 ? 52 : storedFontSize < 60 ? 56 : 64));
  setInput('word-level', savedConfig.captions?.word_level !== false);
  setInput('auto-emojis-enabled', Boolean(savedConfig.captions?.auto_emojis));
  setInput('silence-removal-enabled', Boolean(savedConfig.silence_removal?.enabled));
  setInput('srt-export', savedConfig.captions?.export_srt !== false);
  setInput('progress-enabled', savedConfig.progress_bar?.enabled !== false);
  setInput('thumbnail-enabled', savedConfig.thumbnail?.enabled !== false);
  setInput('grading-enabled', savedConfig.color_grading?.enabled);
  setInput('grading-preset', savedConfig.color_grading?.preset || 'vibrant');
  setInput('zoom-enabled', savedConfig.zoom_effect?.enabled);
  setInput('studio-voice-enabled', savedConfig.studio_voice?.enabled !== false);
  setInput('auto-face-enabled', savedConfig.auto_face_detect?.enabled !== false);
  setInput('outro-enabled', savedConfig.subscribe_outro?.enabled);
  setInput('video-outro-enabled', savedConfig.video_outro?.enabled !== false);
  setInput('smart-hook-enabled', savedConfig.smart_hook?.enabled !== false);
  setInput('smart-hook-text', savedConfig.smart_hook?.text || '🔥 WAIT FOR THIS...');
  setInput('branding-logo-enabled', savedConfig.branding?.enabled !== false);
  setInput('branding-logo-path', savedConfig.branding?.logo_path || 'assets/logo.png');
  setInput('music-enabled', savedConfig.background_music?.enabled);
  setInput('music-file', savedConfig.background_music?.file || 'music/background.mp3');
  setInput('ramp-enabled', savedConfig.speed_ramp?.enabled);
  setInput('gif-enabled', savedConfig.preview_gif?.enabled);
  setInput('audio-normalize', savedConfig.audio_normalize?.enabled !== false);
  setInput('watermark-enabled', savedConfig.watermark?.enabled);
  setInput('youtube-handle', savedConfig.watermark?.youtube_channel || '');
  setInput('instagram-handle', savedConfig.watermark?.instagram_id || '');
  setInput('setting-model', savedConfig.captions?.model || 'small');
  setInput('setting-device', savedConfig.captions?.device || 'cpu');
  setInput('setting-compute', savedConfig.captions?.compute_type || 'int8');
  setInput('setting-beam', savedConfig.captions?.beam_size || 5);
  setInput('setting-yt-auth-mode', savedConfig.youtube_auth?.mode || 'none');
  setInput('setting-yt-auth-browser', savedConfig.youtube_auth?.browser || 'firefox');
  const cookieBadge = $('cookies-status-badge');
  if (cookieBadge) {
    const hasCookies = Boolean(savedConfig.youtube_auth?.cookies_file_exists);
    const mode = savedConfig.youtube_auth?.mode || 'none';
    if (mode === 'cookies_file' && hasCookies) {
      cookieBadge.textContent = 'COOKIES.TXT ACTIVE';
      cookieBadge.style.borderColor = '#48d7ae';
      cookieBadge.style.color = '#48d7ae';
    } else if (mode === 'browser') {
      cookieBadge.textContent = `BROWSER: ${(savedConfig.youtube_auth?.browser || 'firefox').toUpperCase()}`;
      cookieBadge.style.borderColor = '#00e5ff';
      cookieBadge.style.color = '#00e5ff';
    } else if (hasCookies) {
      cookieBadge.textContent = 'COOKIES SAVED (OFF)';
      cookieBadge.style.borderColor = '';
      cookieBadge.style.color = '';
    } else {
      cookieBadge.textContent = 'NOT SET';
      cookieBadge.style.borderColor = '';
      cookieBadge.style.color = '';
    }
  }
  $('caption-controls').classList.toggle('disabled', !getInput('captions-enabled'));
  $('url-counter').textContent = `${configuredUrls.length} URL${configuredUrls.length === 1 ? '' : 's'} added`;
  updateExportCount();
  updateEditorReadouts();
}

function collectConfig() {
  const config = deepMerge(DEFAULTS, savedConfig);
  const configuredUrls = $('video-urls').value.split(/\r?\n/).map(url => url.trim()).filter(Boolean);
  config.url = configuredUrls[0] || '';
  config.urls = configuredUrls.slice(1);
  config.num_clips = Number(getInput('num-clips'));
  config.clip_duration_seconds = Number(getInput('clip-duration'));
  config.creator = getInput('creator');
  config.layout_template = getInput('layout');
  config.layout_settings = {
    crop_top_pct: Number(getInput('crop-top') || 0),
    crop_bottom_pct: Number(getInput('crop-bottom') || 0),
    crop_left_pct: Number(getInput('crop-left') || 0),
    crop_right_pct: Number(getInput('crop-right') || 0),
    focus_x: Number(getInput('focus-x') || 50),
    focus_y: Number(getInput('focus-y') || 50),
    region_mode: cropRegionMode === 'top' ? 'top_only' : (cropRegionMode === 'bottom' ? 'bottom_only' : 'both'),
    crop_fit_mode: $('crop-fill-panel')?.checked ? 'cover' : 'contain',
    top_region: { ...cropRegions.top },
    bottom_region: { ...cropRegions.bottom },
    split_ratio_pct: Number(getInput('split-ratio') || 50)
  };
  config.styling = {
    ...config.styling,
    header_title: getInput('header-title').trim(),
    sub_header: getInput('sub-header').trim(),
    hide_header: Boolean($('hide-header-pill')?.checked)
  };
  config.platforms = {
    youtube_shorts: Boolean(getInput('platform-youtube')),
    youtube_shorts_fullblur: Boolean(getInput('platform-shorts-blur')),
    instagram_reels: false,
    tiktok: false,
    youtube_widescreen: Boolean(getInput('platform-wide'))
  };
  config.audio_language = getInput('audio-language') || 'hi';
  config.captions = {
    ...config.captions, enabled: getInput('captions-enabled'), position: getInput('caption-position') || 'between_split', language: getInput('caption-language'),
    model: getInput('caption-model'), font_size: Number(getInput('caption-size')),
    device: getInput('setting-device') || config.captions.device || 'cpu',
    compute_type: getInput('setting-compute') || config.captions.compute_type || 'int8',
    beam_size: Number(getInput('setting-beam') || config.captions.beam_size || 1),
    word_level: getInput('word-level'), words_per_line: 3, export_srt: getInput('srt-export'),
    auto_emojis: Boolean(getInput('auto-emojis-enabled'))
  };
  config.silence_removal = { enabled: getInput('silence-removal-enabled'), threshold_db: -32, min_duration: 0.8 };
  config.progress_bar = { ...config.progress_bar, enabled: getInput('progress-enabled') };
  config.thumbnail = { ...config.thumbnail, enabled: getInput('thumbnail-enabled') };
  config.color_grading = { ...config.color_grading, enabled: getInput('grading-enabled'), preset: getInput('grading-preset') };
  config.zoom_effect = { ...config.zoom_effect, enabled: getInput('zoom-enabled'), intensity: 1.05 };
  config.studio_voice = { enabled: getInput('studio-voice-enabled') };
  config.auto_face_detect = { enabled: getInput('auto-face-enabled') };
  config.subscribe_outro = { ...config.subscribe_outro, enabled: getInput('outro-enabled') };
  config.background_music = { ...config.background_music, enabled: getInput('music-enabled'), file: getInput('music-file').trim() || 'music/background.mp3' };
  config.speed_ramp = { ...config.speed_ramp, enabled: getInput('ramp-enabled') };
  config.preview_gif = { ...config.preview_gif, enabled: getInput('gif-enabled') };
  config.video_outro = { enabled: getInput('video-outro-enabled') };
  config.smart_hook = {
    ...config.smart_hook,
    enabled: getInput('smart-hook-enabled'),
    text: getInput('smart-hook-text').trim() || '🔥 WAIT FOR THIS...',
    duration_seconds: 2.5
  };
  config.branding = {
    ...config.branding,
    enabled: getInput('branding-logo-enabled'),
    logo_path: getInput('branding-logo-path').trim() || 'assets/logo.png'
  };
  config.audio_normalize = { ...config.audio_normalize, enabled: getInput('audio-normalize') };
  config.audio_sync = {
    ...config.audio_sync,
    enabled: getInput('audio-sync-enabled'),
    offset_ms: Math.max(-5000, Math.min(5000, Number(getInput('audio-sync-offset') || 0)))
  };
  config.watermark = { ...config.watermark, enabled: getInput('watermark-enabled'), youtube_channel: getInput('youtube-handle').trim(), instagram_id: getInput('instagram-handle').trim() };
  config.clip_history = { ...config.clip_history, enabled: true };
  if (currentMode === 'manual') {
    const start = parseTimestamp(getInput('manual-start'));
    const end = parseTimestamp(getInput('manual-end'));
    if (start === null || end === null || end <= start) throw new Error('Enter a valid start and end time. End time must be later than start time.');
    config.manual_moment = { start, end, title: getInput('manual-title').trim() || 'Manual clip' };
    config.clip_duration_seconds = end - start;
    config.num_clips = 1;
  } else {
    delete config.manual_moment;
  }
  return config;
}

function parseTimestamp(value) {
  const raw = String(value || '').trim();
  if (!raw) return null;
  if (/^\d+(?:\.\d+)?$/.test(raw)) {
    const secs = Number(raw);
    return Number.isFinite(secs) && secs >= 0 ? Math.floor(secs) : null;
  }
  const parts = raw.split(':').map(Number);
  if (parts.length < 2 || parts.length > 3 || parts.some(n => !Number.isFinite(n) || n < 0)) return null;
  if (parts.slice(1).some(n => n >= 60)) return null;
  if (parts.length === 2) return parts[0] * 60 + parts[1];
  return parts[0] * 3600 + parts[1] * 60 + parts[2];
}

function updateExportCount() {
  const count = ['platform-youtube','platform-shorts-blur','platform-wide'].filter(id => getInput(id)).length;
  $('export-count').textContent = `${count} selected`;
}
['platform-youtube','platform-shorts-blur','platform-wide'].forEach(id => $(id)?.addEventListener('change', updateExportCount));
$('captions-enabled').addEventListener('change', () => $('caption-controls').classList.toggle('disabled', !getInput('captions-enabled')));
['crop-top','crop-bottom','crop-left','crop-right','focus-x','focus-y','audio-sync-offset'].forEach(id => {
  $(id).addEventListener('input', updateEditorReadouts);
});
$('layout').addEventListener('change', updateEditorReadouts);
$('reset-crop').addEventListener('click', () => {
  ['crop-top','crop-bottom','crop-left','crop-right'].forEach(id => setInput(id, 0));
  setInput('focus-x', 50);
  setInput('focus-y', 50);
  resetDualCropRegions();
  updateEditorReadouts();
  notify('Crop settings reset.');
});
$('split-ratio').addEventListener('input', () => {
  const val = Number(getInput('split-ratio') || 50);
  document.querySelectorAll('[data-preset-ratio]').forEach(b => b.classList.toggle('active', Number(b.dataset.presetRatio) === val));
  updateEditorReadouts();
  renderCropRegions();
  renderDualCropPreview();
});
function normalizeCropRegion(region, fallback) {
  const value = region && typeof region === 'object' ? region : fallback;
  let x = clamp(Number(value.x ?? fallback.x), 0, 0.95);
  let y = clamp(Number(value.y ?? fallback.y), 0, 0.95);
  let w = clamp(Number(value.w ?? fallback.w), 0.05, 1 - x);
  let h = clamp(Number(value.h ?? fallback.h), 0.05, 1 - y);
  return { x, y, w, h };
}
function clamp(value, min, max) { return Math.max(min, Math.min(max, Number.isFinite(value) ? value : min)); }
function cropRegionInfo(region) {
  return `${Math.round(region.x * 100)}%, ${Math.round(region.y * 100)}% · ${Math.round(region.w * 100)} × ${Math.round(region.h * 100)}%`;
}
function updateDimensionSliders() {
  const reg = cropRegions[activeCropRegion];
  if (!reg) return;
  const wPct = Math.round(reg.w * 100);
  const hPct = Math.round(reg.h * 100);
  const wSlider = $('box-width-slider');
  const hSlider = $('box-height-slider');
  const wVal = $('box-width-val');
  const hVal = $('box-height-val');
  if (wSlider) wSlider.value = wPct;
  if (wVal) wVal.textContent = `${wPct}%`;
  if (hSlider) hSlider.value = hPct;
  if (hVal) hVal.textContent = `${hPct}%`;
}

function setCropRegionMode(mode, silent = false) {
  cropRegionMode = ['both', 'top', 'bottom'].includes(mode) ? mode : 'both';

  document.querySelectorAll('[data-crop-mode]').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.cropMode === cropRegionMode);
  });

  const topTab = document.querySelector('[data-region-tab="top"]');
  const bottomTab = document.querySelector('[data-region-tab="bottom"]');
  const topPanelBtn = $('select-top-panel-btn');
  const bottomPanelBtn = $('select-bottom-panel-btn');
  const splitGroup = document.querySelector('.preset-ratio-group');
  const splitRatioField = document.querySelector('.split-ratio-field');

  if (cropRegionMode === 'top') {
    activeCropRegion = 'top';
    if (topTab) topTab.style.display = '';
    if (bottomTab) bottomTab.style.display = 'none';
    if (topPanelBtn) topPanelBtn.style.display = '';
    if (bottomPanelBtn) bottomPanelBtn.style.display = 'none';
    if (splitGroup) splitGroup.style.display = 'none';
    if (splitRatioField) splitRatioField.style.display = 'none';
    if (!silent) notify('🔝 Only TOP Video selected (full 9:16 vertical short).');
  } else if (cropRegionMode === 'bottom') {
    activeCropRegion = 'bottom';
    if (topTab) topTab.style.display = 'none';
    if (bottomTab) bottomTab.style.display = '';
    if (topPanelBtn) topPanelBtn.style.display = 'none';
    if (bottomPanelBtn) bottomPanelBtn.style.display = '';
    if (splitGroup) splitGroup.style.display = 'none';
    if (splitRatioField) splitRatioField.style.display = 'none';
    if (!silent) notify('🔽 Only BOTTOM Video selected (full 9:16 vertical short).');
  } else {
    if (topTab) topTab.style.display = '';
    if (bottomTab) bottomTab.style.display = '';
    if (topPanelBtn) topPanelBtn.style.display = '';
    if (bottomPanelBtn) bottomPanelBtn.style.display = '';
    if (splitGroup) splitGroup.style.display = '';
    if (splitRatioField) splitRatioField.style.display = '';
    if (!silent) notify('✂️ Split Screen mode enabled (Top + Bottom).');
  }

  updateDimensionSliders();
  renderCropRegions();
}

function setActiveCropRegion(name) {
  if (cropRegionMode === 'top') name = 'top';
  else if (cropRegionMode === 'bottom') name = 'bottom';
  activeCropRegion = name === 'bottom' ? 'bottom' : 'top';
  document.querySelectorAll('[data-region-tab]').forEach(button => button.classList.toggle('active', button.dataset.regionTab === activeCropRegion));
  document.querySelectorAll('[data-panel]').forEach(button => button.classList.toggle('active', button.dataset.panel === activeCropRegion));
  updateZoomSlider();
  updateDimensionSliders();
  renderCropRegions();
}
function resetDualCropRegions() {
  cropRegions = structuredCloneSafe(CROP_REGION_DEFAULTS);
  if ($('lock-panel-aspect')?.checked) {
    fitPanelAspect('top');
    fitPanelAspect('bottom');
  }
  renderCropRegions();
}
function renderCropRegions() {
  ['top','bottom'].forEach(name => {
    const box = $(`crop-box-${name}`);
    if (!box) return;
    const region = cropRegions[name];
    box.style.left = `${region.x * 100}%`;
    box.style.top = `${region.y * 100}%`;
    box.style.width = `${region.w * 100}%`;
    box.style.height = `${region.h * 100}%`;
    box.classList.toggle('active', name === activeCropRegion);

    if (cropRegionMode === 'top') {
      box.style.display = name === 'top' ? 'block' : 'none';
    } else if (cropRegionMode === 'bottom') {
      box.style.display = name === 'bottom' ? 'block' : 'none';
    } else {
      box.style.display = 'block';
    }
  });
  const topInfo = $('top-region-info');
  const bottomInfo = $('bottom-region-info');
  if (topInfo) topInfo.textContent = cropRegionInfo(cropRegions.top);
  if (bottomInfo) bottomInfo.textContent = cropRegionInfo(cropRegions.bottom);
  document.querySelectorAll('[data-region-tab]').forEach(button => button.classList.toggle('active', button.dataset.regionTab === activeCropRegion));
  document.querySelectorAll('[data-panel]').forEach(button => button.classList.toggle('active', button.dataset.panel === activeCropRegion));
  updateDimensionSliders();
  renderDualCropPreview();
}
function cropPointerPoint(event) {
  const rect = $('crop-source-stage').getBoundingClientRect();
  return { x: clamp((event.clientX - rect.left) / rect.width, 0, 1), y: clamp((event.clientY - rect.top) / rect.height, 0, 1) };
}

function isPointInsideRegion(pt, region) {
  return pt.x >= region.x && pt.x <= (region.x + region.w) &&
         pt.y >= region.y && pt.y <= (region.y + region.h);
}

function computeResizedCropRegion(original, dx, dy, handle, lockAspect, panelAspect, videoAspect) {
  const normAspect = panelAspect / Math.max(0.1, videoAspect);

  if (!lockAspect) {
    let left = original.x, right = original.x + original.w;
    let top = original.y, bottom = original.y + original.h;
    const h = handle || '';
    if (h.includes('w')) left = clamp(original.x + dx, 0, right - 0.04);
    if (h.includes('e')) right = clamp(original.x + original.w + dx, left + 0.04, 1);
    if (h.includes('n')) top = clamp(original.y + dy, 0, bottom - 0.04);
    if (h.includes('s')) bottom = clamp(original.y + original.h + dy, top + 0.04, 1);
    return { x: left, y: top, w: right - left, h: bottom - top };
  }

  const h = handle || '';
  let newW = original.w;
  let newH = original.h;
  let newX = original.x;
  let newY = original.y;

  if (h === 'e') {
    newW = clamp(original.w + dx, 0.05, 1 - original.x);
    newH = newW / normAspect;
    if (newH > 1) { newH = 1; newW = newH * normAspect; }
    const cy = original.y + original.h / 2;
    newY = clamp(cy - newH / 2, 0, 1 - newH);
    newX = original.x;
  } else if (h === 'w') {
    newW = clamp(original.w - dx, 0.05, original.x + original.w);
    newH = newW / normAspect;
    if (newH > 1) { newH = 1; newW = newH * normAspect; }
    newX = (original.x + original.w) - newW;
    const cy = original.y + original.h / 2;
    newY = clamp(cy - newH / 2, 0, 1 - newH);
  } else if (h === 's') {
    newH = clamp(original.h + dy, 0.05, 1 - original.y);
    newW = newH * normAspect;
    if (newW > 1) { newW = 1; newH = newW / normAspect; }
    const cx = original.x + original.w / 2;
    newX = clamp(cx - newW / 2, 0, 1 - newW);
    newY = original.y;
  } else if (h === 'n') {
    newH = clamp(original.h - dy, 0.05, original.y + original.h);
    newW = newH * normAspect;
    if (newW > 1) { newW = 1; newH = newW / normAspect; }
    newY = (original.y + original.h) - newH;
    const cx = original.x + original.w / 2;
    newX = clamp(cx - newW / 2, 0, 1 - newW);
  } else if (h === 'se') {
    const scale = Math.max((original.w + dx) / Math.max(0.01, original.w), (original.h + dy) / Math.max(0.01, original.h));
    newW = clamp(original.w * scale, 0.05, 1 - original.x);
    newH = newW / normAspect;
    if (original.y + newH > 1) { newH = 1 - original.y; newW = newH * normAspect; }
    newX = original.x; newY = original.y;
  } else if (h === 'sw') {
    const scale = Math.max((original.w - dx) / Math.max(0.01, original.w), (original.h + dy) / Math.max(0.01, original.h));
    newW = clamp(original.w * scale, 0.05, original.x + original.w);
    newH = newW / normAspect;
    if (original.y + newH > 1) { newH = 1 - original.y; newW = newH * normAspect; }
    newX = (original.x + original.w) - newW; newY = original.y;
  } else if (h === 'ne') {
    const scale = Math.max((original.w + dx) / Math.max(0.01, original.w), (original.h - dy) / Math.max(0.01, original.h));
    newW = clamp(original.w * scale, 0.05, 1 - original.x);
    newH = newW / normAspect;
    if (newH > original.y + original.h) { newH = original.y + original.h; newW = newH * normAspect; }
    newX = original.x; newY = (original.y + original.h) - newH;
  } else if (h === 'nw') {
    const scale = Math.max((original.w - dx) / Math.max(0.01, original.w), (original.h - dy) / Math.max(0.01, original.h));
    newW = clamp(original.w * scale, 0.05, original.x + original.w);
    newH = newW / normAspect;
    if (newH > original.y + original.h) { newH = original.y + original.h; newW = newH * normAspect; }
    newX = (original.x + original.w) - newW; newY = (original.y + original.h) - newH;
  }

  return { x: clamp(newX, 0, 1 - newW), y: clamp(newY, 0, 1 - newH), w: newW, h: newH };
}

function cropBoxPointerDown(event) {
  const currentLayout = getInput('layout');
  if ((currentLayout !== 'dual_region_split' && currentLayout !== 'floating_pip') || $('crop-source-stage').classList.contains('hidden')) return;
  const stage = $('crop-source-stage');
  const point = cropPointerPoint(event);
  const targetBox = event.target.closest('[data-region-box]');
  const handle = event.target.closest('[data-handle]')?.dataset.handle || null;
  let regionName = targetBox?.dataset.regionBox;

  // If clicked on a resize handle of a box, stay on that box;
  // otherwise check overlapping regions so smaller inner box (e.g. facecam) is always clickable
  if (handle && regionName) {
    if (regionName !== activeCropRegion) {
      setActiveCropRegion(regionName);
    }
  } else if (cropRegionMode === 'top') {
    setActiveCropRegion('top');
    if (isPointInsideRegion(point, cropRegions.top)) regionName = 'top';
  } else if (cropRegionMode === 'bottom') {
    setActiveCropRegion('bottom');
    if (isPointInsideRegion(point, cropRegions.bottom)) regionName = 'bottom';
  } else {
    const inTop = isPointInsideRegion(point, cropRegions.top);
    const inBottom = isPointInsideRegion(point, cropRegions.bottom);
    if (inTop && !inBottom) {
      setActiveCropRegion('top');
      regionName = 'top';
    } else if (inBottom && !inTop) {
      setActiveCropRegion('bottom');
      regionName = 'bottom';
    } else if (inTop && inBottom) {
      const topArea = cropRegions.top.w * cropRegions.top.h;
      const bottomArea = cropRegions.bottom.w * cropRegions.bottom.h;
      const target = topArea <= bottomArea ? 'top' : 'bottom';
      setActiveCropRegion(target);
      regionName = target;
    }
  }

  const shouldDraw = forceDrawCropRegion;
  forceDrawCropRegion = false;
  $('draw-new-region')?.classList.remove('armed');

  // If not in drawing mode and clicked outside any box, do NOT destroy the box!
  if (!shouldDraw && !regionName) {
    return;
  }

  event.preventDefault();
  stage.setPointerCapture?.(event.pointerId);
  const startRegion = { ...cropRegions[activeCropRegion] };
  cropPointerAction = {
    pointerId: event.pointerId,
    type: shouldDraw ? 'draw' : (handle ? 'resize' : 'move'),
    handle,
    start: point,
    region: startRegion
  };
  if (shouldDraw) {
    cropRegions[activeCropRegion] = { x: point.x, y: point.y, w: 0.05, h: 0.05 };
  }
  renderCropRegions();
}

function cropBoxPointerMove(event) {
  if (!cropPointerAction || cropPointerAction.pointerId !== event.pointerId) return;
  const point = cropPointerPoint(event);
  const action = cropPointerAction;
  const dx = point.x - action.start.x;
  const dy = point.y - action.start.y;
  const original = action.region;
  let next = { ...original };
  const lockAspect = Boolean($('lock-panel-aspect')?.checked && cropPreviewAspect);
  const splitRatio = Number(getInput('split-ratio') || 50) / 100;
  const panelAspect = (1080 / (1920 * (activeCropRegion === 'top' ? splitRatio : (1 - splitRatio))));

  if (action.type === 'draw') {
    let w = Math.max(0.05, Math.abs(dx));
    let x = dx >= 0 ? action.start.x : action.start.x - w;
    let h, y;
    if (lockAspect) {
      const normAspect = panelAspect / Math.max(0.1, cropPreviewAspect);
      h = w / normAspect;
      y = dy >= 0 ? action.start.y : action.start.y - h;
    } else {
      h = Math.max(0.05, Math.abs(dy));
      y = dy >= 0 ? action.start.y : action.start.y - h;
    }
    next = { x: clamp(x, 0, 1 - w), y: clamp(y, 0, 1 - h), w, h };
    next = normalizeCropRegion(next, CROP_REGION_DEFAULTS[activeCropRegion]);
  } else if (action.type === 'move') {
    next.x = clamp(original.x + dx, 0, 1 - original.w);
    next.y = clamp(original.y + dy, 0, 1 - original.h);
  } else {
    next = computeResizedCropRegion(original, dx, dy, action.handle, lockAspect, panelAspect, cropPreviewAspect);
  }
  cropRegions[activeCropRegion] = normalizeCropRegion(next, CROP_REGION_DEFAULTS[activeCropRegion]);
  updateZoomSlider();
  renderCropRegions();
}

function cropBoxPointerUp(event) {
  if (cropPointerAction && cropPointerAction.pointerId === event.pointerId) {
    $('crop-source-stage')?.releasePointerCapture?.(event.pointerId);
    cropPointerAction = null;
  }
}
function fitPanelAspect(panelName) {
  const name = panelName || activeCropRegion;
  const splitRatio = Number(getInput('split-ratio') || 50) / 100;
  const panelAspect = (1080 / (1920 * (name === 'top' ? splitRatio : (1 - splitRatio))));
  const videoAspect = cropPreviewAspect || (16 / 9);
  const normAspect = panelAspect / Math.max(0.1, videoAspect);

  let reg = cropRegions[name];
  if (!reg) return;
  const cx = reg.x + reg.w / 2;
  const cy = reg.y + reg.h / 2;

  let newW, newH;
  if (name === 'top') {
    newW = clamp(reg.w || 0.44, 0.28, 0.85);
    newH = newW / normAspect;
    if (newH > 0.95) {
      newH = 0.95;
      newW = newH * normAspect;
    }
  } else {
    newH = 0.92;
    newW = newH * normAspect;
    if (newW > 1.0) {
      newW = 1.0;
      newH = newW / normAspect;
    }
  }

  reg.w = newW;
  reg.h = newH;
  reg.x = clamp(cx - newW / 2, 0, 1 - newW);
  reg.y = clamp(cy - newH / 2, 0, 1 - newH);

  updateZoomSlider();
  renderCropRegions();
  renderDualCropPreview();
}

function alignActiveRegion(alignX, alignY) {
  const reg = cropRegions[activeCropRegion];
  if (!reg) return;
  if (alignX === 'left') reg.x = 0;
  else if (alignX === 'center') reg.x = clamp((1 - reg.w) / 2, 0, 1 - reg.w);
  else if (alignX === 'right') reg.x = clamp(1 - reg.w, 0, 1 - reg.w);

  if (alignY === 'top') reg.y = 0;
  else if (alignY === 'middle') reg.y = clamp((1 - reg.h) / 2, 0, 1 - reg.h);
  else if (alignY === 'bottom') reg.y = clamp(1 - reg.h, 0, 1 - reg.h);

  renderCropRegions();
  renderDualCropPreview();
}

function zoomActiveRegion(factor) {
  const reg = cropRegions[activeCropRegion];
  if (!reg) return;
  const cx = reg.x + reg.w / 2;
  const cy = reg.y + reg.h / 2;

  let newW, newH;
  if ($('lock-panel-aspect')?.checked) {
    const splitRatio = Number(getInput('split-ratio') || 50) / 100;
    const panelAspect = (1080 / (1920 * (activeCropRegion === 'top' ? splitRatio : (1 - splitRatio))));
    const videoAspect = cropPreviewAspect || (16 / 9);
    const normAspect = panelAspect / Math.max(0.1, videoAspect);
    newW = clamp(reg.w * factor, 0.08, 1.0);
    newH = newW / normAspect;
    if (newH > 1.0) { newH = 1.0; newW = newH * normAspect; }
  } else {
    const aspect = reg.w / Math.max(0.05, reg.h);
    newW = clamp(reg.w * factor, 0.05, 1.0);
    newH = clamp(newW / aspect, 0.05, 1.0);
    if (newH >= 1.0 && factor > 1) newW = clamp(newH * aspect, 0.05, 1.0);
  }

  reg.w = newW;
  reg.h = newH;
  reg.x = clamp(cx - newW / 2, 0, 1 - newW);
  reg.y = clamp(cy - newH / 2, 0, 1 - newH);

  updateZoomSlider();
  renderCropRegions();
  renderDualCropPreview();
}

function setZoomFromSlider(percent) {
  const reg = cropRegions[activeCropRegion];
  if (!reg) return;
  const cx = reg.x + reg.w / 2;
  const cy = reg.y + reg.h / 2;

  const baseH = activeCropRegion === 'top' ? 0.45 : 0.90;
  const scale = 100 / Math.max(30, percent);
  let newW, newH;

  if ($('lock-panel-aspect')?.checked) {
    const splitRatio = Number(getInput('split-ratio') || 50) / 100;
    const panelAspect = (1080 / (1920 * (activeCropRegion === 'top' ? splitRatio : (1 - splitRatio))));
    const videoAspect = cropPreviewAspect || (16 / 9);
    const normAspect = panelAspect / Math.max(0.1, videoAspect);
    newH = clamp(baseH * scale, 0.06, 1.0);
    newW = clamp(newH * normAspect, 0.06, 1.0);
    newH = newW / normAspect;
  } else {
    const aspect = reg.w / Math.max(0.05, reg.h);
    newH = clamp(baseH * scale, 0.05, 1.0);
    newW = clamp(newH * aspect, 0.05, 1.0);
    if (newW >= 1.0) newH = clamp(newW / aspect, 0.05, 1.0);
  }

  reg.w = newW;
  reg.h = newH;
  reg.x = clamp(cx - newW / 2, 0, 1 - newW);
  reg.y = clamp(cy - newH / 2, 0, 1 - newH);

  const readout = $('panel-zoom-val');
  if (readout) readout.textContent = `${Math.round(percent)}%`;

  renderCropRegions();
  renderDualCropPreview();
}

function updateZoomSlider() {
  const reg = cropRegions[activeCropRegion];
  if (!reg) return;
  const baseH = activeCropRegion === 'top' ? 0.45 : 0.90;
  const pct = clamp(Math.round((baseH / Math.max(0.01, reg.h)) * 100), 50, 220);
  const slider = $('panel-zoom-slider');
  const readout = $('panel-zoom-val');
  if (slider) slider.value = pct;
  if (readout) readout.textContent = `${pct}%`;
}

function drawRegionIntoCanvas(ctx, video, region, dx, dy, dw, dh) {
  const sourceW = video.videoWidth * region.w;
  const sourceH = video.videoHeight * region.h;
  let sx = video.videoWidth * region.x;
  let sy = video.videoHeight * region.y;
  let sw = sourceW;
  let sh = sourceH;
  const fillPanel = $('crop-fill-panel') ? Boolean($('crop-fill-panel').checked) : true;

  if (!fillPanel) {
    // Exact Box Fit: render 100% of the selected width & height without cropping edges
    ctx.fillStyle = '#080c14';
    ctx.fillRect(dx, dy, dw, dh);
    const scale = Math.min(dw / Math.max(1, sw), dh / Math.max(1, sh));
    const drawW = sw * scale;
    const drawH = sh * scale;
    const drawX = dx + (dw - drawW) / 2;
    const drawY = dy + (dh - drawH) / 2;
    ctx.drawImage(video, sx, sy, sw, sh, drawX, drawY, drawW, drawH);
    return;
  }

  const sourceAspect = sw / sh;
  const targetAspect = dw / dh;
  if (Math.abs(sourceAspect - targetAspect) > 0.015) {
    if (sourceAspect > targetAspect) {
      const desiredW = sh * targetAspect;
      sx += (sw - desiredW) / 2;
      sw = desiredW;
    } else {
      const desiredH = sw / targetAspect;
      sy += (sh - desiredH) / 2;
      sh = desiredH;
    }
  }
  ctx.drawImage(video, sx, sy, sw, sh, dx, dy, dw, dh);
}
function drawSafeRoundRect(ctx, x, y, w, h, r) {
  if (typeof ctx.roundRect === 'function') {
    ctx.beginPath();
    ctx.roundRect(x, y, w, h, r);
  } else {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r);
    ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r);
    ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.closePath();
  }
}

function drawModernHeader(ctx, width, height, title, subtitle) {
  ctx.save();
  const pillW = Math.min(width * 0.84, Math.max(160, title.length * 8 + 48));
  const pillH = 26;
  const pillX = (width - pillW) / 2;
  const pillY = 14;
  const radius = 13;

  // Frosted glass background
  ctx.fillStyle = 'rgba(12, 16, 26, 0.88)';
  ctx.strokeStyle = 'rgba(0, 229, 255, 0.75)';
  ctx.lineWidth = 1.2;
  ctx.shadowColor = 'rgba(0, 229, 255, 0.3)';
  ctx.shadowBlur = 6;
  drawSafeRoundRect(ctx, pillX, pillY, pillW, pillH, radius);
  ctx.fill();
  ctx.stroke();
  ctx.shadowBlur = 0;

  // Title with live dot
  ctx.fillStyle = '#00e5ff';
  ctx.font = 'bold 8px sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText('●', pillX + 16, pillY + 13);

  ctx.fillStyle = '#ffffff';
  ctx.font = 'bold 9px sans-serif';
  ctx.fillText(title, width / 2 + 4, pillY + 9);

  // Subtitle
  ctx.fillStyle = '#00e5ff';
  ctx.font = 'bold 6.5px sans-serif';
  ctx.fillText(subtitle, width / 2 + 4, pillY + 19);

  ctx.restore();
}

function renderDualCropPreview() {
  const canvas = $('dual-output-preview');
  const video = $('crop-source-video');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const width = canvas.width, height = canvas.height;
  const currentLayout = getInput('layout');
  const isPip = currentLayout === 'floating_pip';
  const isSplit = currentLayout === 'dual_region_split' || currentLayout === 'streamer_split';

  ctx.fillStyle = '#0a0d14';
  ctx.fillRect(0, 0, width, height);

  const hideHeaderPill = Boolean($('hide-header-pill')?.checked);
  const userTitleInput = getInput('header-title');
  const userSubInput = getInput('sub-header');
  const rawTitle = (userTitleInput || '✨ UNIQUE AI TITLE PER CLIP').toUpperCase().slice(0, 26);
  const rawSub = (userSubInput || (isPip ? 'GAMING + FACECAM PIP' : 'AUTO VIRAL HOOK · NO REPEATS')).toUpperCase().slice(0, 32);

  if (!video || video.readyState < 2 || !video.videoWidth || (!isSplit && !isPip)) {
    if (!hideHeaderPill) {
      drawModernHeader(ctx, width, height, rawTitle, rawSub);
    }
    ctx.fillStyle = '#68778d';
    ctx.font = '11px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('Paste YouTube URL or Load Local File', width / 2, height * 0.48);
    ctx.font = '9px sans-serif';
    ctx.fillStyle = '#425166';
    ctx.fillText('to preview live 9:16 interactive framing', width / 2, height * 0.53);
    return;
  }

  try {
    const drawCornerBrackets = (bx, by, bw, bh, color, badgeText) => {
      ctx.strokeStyle = color;
      ctx.lineWidth = 2.5;
      const cl = 12;
      ctx.beginPath(); ctx.moveTo(bx, by + cl); ctx.lineTo(bx, by); ctx.lineTo(bx + cl, by); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(bx + bw - cl, by); ctx.lineTo(bx + bw); ctx.lineTo(bx + bw, by + cl); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(bx, by + bh - cl); ctx.lineTo(bx, by + bh); ctx.lineTo(bx + cl, by + bh); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(bx + bw - cl, by + bh); ctx.lineTo(bx + bw, by + bh); ctx.lineTo(bx + bw, by + bh - cl); ctx.stroke();

      const pw = Math.min(bw - 20, Math.max(110, badgeText.length * 6 + 18));
      const ph = 15;
      const px = bx + 8;
      const py = by + 8;
      ctx.fillStyle = 'rgba(8, 14, 22, 0.85)';
      ctx.strokeStyle = color;
      ctx.lineWidth = 1;
      drawSafeRoundRect(ctx, px, py, pw, ph, 4);
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = color;
      ctx.font = 'bold 7px sans-serif';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(badgeText, px + 6, py + 8);
    };

    if (isPip) {
      drawRegionIntoCanvas(ctx, video, cropRegions.bottom, 0, 0, width, height);
      const grad = ctx.createLinearGradient(0, 0, 0, 90);
      grad.addColorStop(0, 'rgba(10, 14, 22, 0.7)');
      grad.addColorStop(1, 'rgba(10, 14, 22, 0.0)');
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, width, 90);

      const pipW = Math.round(width * 0.38);
      const pipH = Math.round(pipW * 0.78);
      const pipX = width - pipW - 14;
      const pipY = 48;
      ctx.save();
      drawSafeRoundRect(ctx, pipX, pipY, pipW, pipH, 8);
      ctx.clip();
      drawRegionIntoCanvas(ctx, video, cropRegions.top, pipX, pipY, pipW, pipH);
      ctx.restore();

      ctx.save();
      ctx.strokeStyle = '#00e5ff';
      ctx.lineWidth = 2;
      ctx.shadowColor = '#00e5ff';
      ctx.shadowBlur = 8;
      drawSafeRoundRect(ctx, pipX, pipY, pipW, pipH, 8);
      ctx.stroke();
      ctx.restore();
    } else if (cropRegionMode === 'top') {
      drawRegionIntoCanvas(ctx, video, cropRegions.top, 0, 0, width, height);
      ctx.save();
      drawCornerBrackets(3, 3, width - 6, height - 6, '#48d7ae', '🟢 ONLY TOP ACTIVE · Full 9:16');
      ctx.restore();
    } else if (cropRegionMode === 'bottom') {
      drawRegionIntoCanvas(ctx, video, cropRegions.bottom, 0, 0, width, height);
      ctx.save();
      drawCornerBrackets(3, 3, width - 6, height - 6, '#5b9eff', '🔵 ONLY BOTTOM ACTIVE · Full 9:16');
      ctx.restore();
    } else {
      const gap = Math.max(2, Math.round(height * 8 / 1920));
      const ratio = Number(getInput('split-ratio') || 50) / 100;
      const centerY = Math.round(height * ratio);
      const topH = centerY - Math.floor(gap / 2);
      const bottomH = height - centerY - Math.ceil(gap / 2);

      drawRegionIntoCanvas(ctx, video, cropRegions.top, 0, 0, width, topH);
      drawRegionIntoCanvas(ctx, video, cropRegions.bottom, 0, topH + gap, width, bottomH);

      ctx.save();
      ctx.strokeStyle = 'rgba(0, 229, 255, 0.45)';
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.moveTo(8, centerY);
      ctx.lineTo(width - 8, centerY);
      ctx.stroke();

      ctx.strokeStyle = '#00e5ff';
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.moveTo(0, centerY);
      ctx.lineTo(width, centerY);
      ctx.stroke();

      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 0.9;
      ctx.beginPath();
      ctx.moveTo(width * 0.2, centerY);
      ctx.lineTo(width * 0.8, centerY);
      ctx.stroke();

      const splitTopPct = Math.round(ratio * 100);
      const splitBotPct = 100 - splitTopPct;
      const bw = 78, bh = 17;
      const bx = (width - bw) / 2;
      const by = centerY - (bh / 2);
      ctx.fillStyle = '#080d15';
      ctx.strokeStyle = '#00e5ff';
      ctx.lineWidth = 1.3;
      drawSafeRoundRect(ctx, bx, by, bw, bh, 8);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = '#00e5ff';
      ctx.font = 'bold 7.5px sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText("↕ " + splitTopPct + " / " + splitBotPct, width / 2, centerY);
      ctx.restore();

      ctx.save();
      if (activeCropRegion === 'top') {
        ctx.strokeStyle = 'rgba(72, 215, 174, 0.4)';
        ctx.lineWidth = 1.5;
        ctx.strokeRect(1, 1, width - 2, topH - 1);
        drawCornerBrackets(3, 3, width - 6, topH - 5, '#48d7ae', '🟢 TOP ACTIVE · Drag to pan');
      } else if (activeCropRegion === 'bottom') {
        ctx.strokeStyle = 'rgba(91, 158, 255, 0.4)';
        ctx.lineWidth = 1.5;
        ctx.strokeRect(1, topH + gap, width - 2, bottomH - 1);
        drawCornerBrackets(3, topH + gap + 3, width - 6, bottomH - 5, '#5b9eff', '🔵 BOTTOM ACTIVE · Drag to pan');
      }
      ctx.restore();
    }

    if (!hideHeaderPill) {
      drawModernHeader(ctx, width, height, rawTitle, rawSub);
    }
  } catch (error) {
    console.debug('Preview frame unavailable:', error);
  }
}

// ── Interactive 9:16 Output Canvas Handlers ─────────────────
let canvasPointerAction = null;

function canvasPointerPoint(event) {
  const canvas = $('dual-output-preview');
  const rect = canvas.getBoundingClientRect();
  return {
    x: clamp((event.clientX - rect.left) / rect.width, 0, 1),
    y: clamp((event.clientY - rect.top) / rect.height, 0, 1),
    rect
  };
}

function onCanvasPointerDown(event) {
  const canvas = $('dual-output-preview');
  if (!canvas) return;
  const pt = canvasPointerPoint(event);
  const ratio = Number(getInput('split-ratio') || 50) / 100;
  const isDivider = cropRegionMode === 'both' && Math.abs(pt.y - ratio) <= 0.055;

  event.preventDefault();
  canvas.setPointerCapture?.(event.pointerId);

  if (isDivider) {
    canvas.classList.add('resizing');
    canvasPointerAction = {
      type: 'divider',
      pointerId: event.pointerId,
      startY: event.clientY,
      startRatio: ratio * 100,
      rectHeight: pt.rect.height
    };
  } else {
    const targetRegion = cropRegionMode === 'top' ? 'top' : (cropRegionMode === 'bottom' ? 'bottom' : (pt.y < ratio ? 'top' : 'bottom'));
    if (activeCropRegion !== targetRegion) {
      setActiveCropRegion(targetRegion);
    }
    // If box spans full width and aspect lock is checked, auto-fit
    if (cropRegions[targetRegion].w >= 0.97 && lock-panel-aspect?.checked) {
      fitPanelAspect(targetRegion);
    }
    canvas.classList.add('panning');
    canvasPointerAction = {
      type: 'pan',
      region: targetRegion,
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      startCrop: { ...cropRegions[targetRegion] },
      rectWidth: pt.rect.width,
      rectHeight: pt.rect.height
    };
  }
}

function onCanvasPointerMove(event) {
  const canvas = $('dual-output-preview');
  if (!canvas) return;
  const ratio = Number(getInput('split-ratio') || 50) / 100;

  if (!canvasPointerAction) {
    if (cropRegionMode === 'both') {
      const rect = canvas.getBoundingClientRect();
      const yRatio = (event.clientY - rect.top) / rect.height;
      if (Math.abs(yRatio - ratio) <= 0.055) {
        canvas.style.cursor = 'row-resize';
      } else {
        canvas.style.cursor = 'grab';
      }
    } else {
      canvas.style.cursor = 'grab';
    }
    return;
  }

  if (canvasPointerAction.pointerId !== event.pointerId) return;

  if (canvasPointerAction.type === 'divider') {
    const deltaY = event.clientY - canvasPointerAction.startY;
    const deltaPct = (deltaY / canvasPointerAction.rectHeight) * 100;
    const newRatio = clamp(Math.round(canvasPointerAction.startRatio + deltaPct), 15, 80);
    setInput('split-ratio', newRatio);
    document.querySelectorAll('[data-preset-ratio]').forEach(b => b.classList.toggle('active', Number(b.dataset.presetRatio) === newRatio));
    updateEditorReadouts();
    renderCropRegions();
    renderDualCropPreview();
  } else if (canvasPointerAction.type === 'pan') {
    const action = canvasPointerAction;
    const region = action.region;
    const reg = cropRegions[region];
    const deltaPxX = event.clientX - action.startX;
    const deltaPxY = event.clientY - action.startY;

    // Natural 1:1 panning: dragging right reveals right side, moving camera left
    const normDeltaX = -(deltaPxX / action.rectWidth) * action.startCrop.w;
    const normDeltaY = -(deltaPxY / action.rectHeight) * action.startCrop.h;

    reg.x = clamp(action.startCrop.x + normDeltaX, 0, 1 - reg.w);
    reg.y = clamp(action.startCrop.y + normDeltaY, 0, 1 - reg.h);

    renderCropRegions();
    renderDualCropPreview();
  }
}

function onCanvasPointerUp(event) {
  const canvas = $('dual-output-preview');
  if (canvasPointerAction && canvasPointerAction.pointerId === event.pointerId) {
    canvas.releasePointerCapture?.(event.pointerId);
    canvas.classList.remove('panning', 'resizing');
    canvasPointerAction = null;
  }
}

function onCanvasWheel(event) {
  const canvas = $('dual-output-preview');
  if (!canvas) return;
  event.preventDefault();
  const pt = canvasPointerPoint(event);
  const ratio = Number(getInput('split-ratio') || 50) / 100;
  const targetRegion = cropRegionMode === 'top' ? 'top' : (cropRegionMode === 'bottom' ? 'bottom' : (pt.y < ratio ? 'top' : 'bottom'));
  if (activeCropRegion !== targetRegion) {
    setActiveCropRegion(targetRegion);
  }
  const factor = event.deltaY < 0 ? 0.94 : 1.06;
  zoomActiveRegion(factor);
}
function sizeCropPreviewStage() {
  const stage = $('crop-source-stage');
  if (!stage || !cropPreviewAspect) return;
  const parentWidth = stage.parentElement?.clientWidth || 720;
  const maxWidth = Math.min(740, parentWidth);
  const maxHeight = 420;
  const width = Math.max(160, Math.min(maxWidth, maxHeight * cropPreviewAspect));
  const height = width / cropPreviewAspect;
  stage.style.width = `${width}px`;
  stage.style.height = `${height}px`;
}
function loadCropPreviewSource(sourceUrl, isBlob = false) {
  const video = $('crop-source-video');
  if (cropPreviewUrl) {
    try { URL.revokeObjectURL(cropPreviewUrl); } catch (_) { /* already released */ }
    cropPreviewUrl = null;
  }
  if (isBlob) cropPreviewUrl = sourceUrl;
  const loadId = Number(video.dataset.loadId || 0) + 1;
  video.dataset.loadId = String(loadId);
  video.pause();
  video.src = sourceUrl;
  video.load();
  video.addEventListener('loadedmetadata', () => {
    if (Number(video.dataset.loadId) !== loadId) return;
    cropPreviewAspect = video.videoWidth / Math.max(1, video.videoHeight);
    sizeCropPreviewStage();
    $('crop-stage-placeholder').classList.add('hidden');
    $('crop-source-stage').classList.remove('hidden');
    $('crop-player-controls').classList.remove('hidden');
    $('crop-player-seek').value = 0;
    $('crop-player-time').textContent = `00:00 / ${formatPreviewTime(video.duration)}`;
    video.currentTime = 0;
    renderCropRegions();
    // Muted autoplay gives an immediate moving sample; the user can pause to draw accurately.
    video.play().catch(() => {});
  }, { once: true });
  video.addEventListener('error', () => {
    if (Number(video.dataset.loadId) === loadId) notify('The preview video could not be opened by this browser.', true);
  }, { once: true });
}

function firstYouTubeUrl() {
  return $('video-urls').value.split(/\r?\n/).map(value => value.trim()).filter(Boolean)[0] || '';
}
function looksLikeYouTubeUrl(value) {
  try {
    const parsed = new URL(value);
    const host = (parsed.hostname || '').toLowerCase();
    return host === 'youtube.com' || host.endsWith('.youtube.com') || host === 'youtu.be';
  } catch (_) { return false; }
}
function setSourcePreviewStatus(state, title, detail = '') {
  const panel = $('source-preview-panel');
  panel.classList.remove('hidden', 'loading', 'ready', 'error');
  if (state === 'loading') panel.classList.add('loading');
  if (state === 'ready') panel.classList.add('ready');
  if (state === 'error') panel.classList.add('error');
  $('source-preview-status-icon').textContent = state === 'loading' ? '◌' : state === 'ready' ? '✓' : state === 'error' ? '!' : '▶';
  $('source-preview-status-text').textContent = title;
  $('source-preview-meta').textContent = detail;
  $('source-preview-next').disabled = state !== 'ready' || !sourcePreviewData || (sourcePreviewData.sample_count || 0) < 2;
  $('source-preview-open-editor').disabled = state !== 'ready';
}
async function requestSourcePreview(sampleIndex = 0) {
  const url = firstYouTubeUrl();
  if (!url || !looksLikeYouTubeUrl(url)) {
    $('source-preview-panel').classList.add('hidden');
    $('source-preview-refresh').disabled = false;
    $('source-preview-next').disabled = true;
    return;
  }
  const requestId = ++sourcePreviewRequestId;
  sourcePreviewSampleIndex = sampleIndex;
  $('source-preview-auth-btn')?.classList.add('hidden');
  setSourcePreviewStatus('loading', 'Preparing your 10-second source preview…', 'Checking highlight timestamps and downloading a short sample.');
  $('source-preview-next').disabled = true;
  $('source-preview-open-editor').disabled = true;
  $('source-preview-player').classList.add('hidden');
  $('source-preview-refresh').disabled = true;
  try {
    const response = await fetch('/api/source-preview', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ url, sample_index: sampleIndex })
    });
    const data = await response.json();
    if (requestId !== sourcePreviewRequestId) return;
    if (!response.ok) throw new Error(data.detail || 'Could not prepare a video preview.');
    sourcePreviewData = data;
    sourcePreviewSampleIndex = Number(data.sample_index || 0);
    const startLabel = formatLongPreviewTime(data.start_seconds);
    const endLabel = formatLongPreviewTime(data.end_seconds);
    const batchNote = $('video-urls').value.split(/\r?\n/).filter(line => line.trim()).length > 1 ? ' Preview uses the first URL; crop settings apply to the batch.' : '';
    setSourcePreviewStatus('ready', `10-second preview ready · ${data.title || 'YouTube video'}`, `${data.uploader || 'Creator'} · sample ${startLabel}–${endLabel} · detected moment ${data.highlight_timestamp || ''} · ${data.highlight_note || ''}.${batchNote}`);
    const versionedUrl = `${data.preview_url}?v=${Date.now()}`;
    const sourcePlayer = $('source-preview-player');
    sourcePlayer.src = versionedUrl;
    sourcePlayer.load();
    sourcePlayer.classList.remove('hidden');
    sourcePlayer.play().catch(() => {});
    loadCropPreviewSource(versionedUrl, false);
  } catch (error) {
    if (requestId !== sourcePreviewRequestId) return;
    setSourcePreviewStatus('error', 'Automatic preview could not be prepared', error.message || 'Check the YouTube link and try again.');
    const msgLower = String(error.message || '').toLowerCase();
    if (msgLower.includes('confirm your age') || msgLower.includes('cookies') || msgLower.includes('sign in')) {
      $('source-preview-auth-btn')?.classList.remove('hidden');
    }
    $('source-preview-player').classList.add('hidden');
    notify(error.message || 'Could not prepare preview.', true);
  } finally {
    if (requestId === sourcePreviewRequestId) $('source-preview-refresh').disabled = false;
  }
}
function formatLongPreviewTime(value) {
  const seconds = Math.max(0, Math.floor(Number(value) || 0));
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  return h ? `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}` : `${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`;
}
$('crop-preview-file').addEventListener('change', event => {
  const file = event.target.files?.[0];
  if (!file) return;
  if (!file.type.startsWith('video/')) { notify('Choose a video file for the crop preview.', true); return; }
  loadCropPreviewSource(URL.createObjectURL(file), true);
});
$('source-preview-refresh').addEventListener('click', () => requestSourcePreview(sourcePreviewSampleIndex));
$('source-preview-next').addEventListener('click', () => requestSourcePreview(sourcePreviewSampleIndex + 1));
$('source-preview-open-editor').addEventListener('click', () => {
  setInput('layout', 'dual_region_split');
  updateEditorReadouts();
  $('dual-region-editor').scrollIntoView({ behavior: 'smooth', block: 'center' });
});
const aiFaceBtn = $('ai-auto-face-btn');
if (aiFaceBtn) {
  aiFaceBtn.addEventListener('click', async () => {
    const origText = aiFaceBtn.textContent;
    aiFaceBtn.disabled = true;
    aiFaceBtn.textContent = '✨ Detecting face…';
    try {
      const previewUrl = sourcePreviewData?.preview_url || '';
      const response = await fetch('/api/auto-face-detect', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ preview_url: previewUrl })
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Could not detect face.');
      if (data.top_region) {
        cropRegions.top = normalizeCropRegion(data.top_region, CROP_REGION_DEFAULTS.top);
        renderCropRegions();
        renderDualCropPreview();
        notify('✨ AI Facecam detected and centered!');
      }
    } catch (err) {
      notify('Face detection: ' + err.message, true);
    } finally {
      aiFaceBtn.disabled = false;
      aiFaceBtn.textContent = origText;
    }
  });
}
document.addEventListener('click', (event) => {
  const copyBtn = event.target.closest('[data-copy-meta]');
  if (copyBtn) {
    const textToCopy = copyBtn.dataset.copyMeta;
    navigator.clipboard.writeText(textToCopy).then(() => {
      notify('✓ Title & Hashtags copied! Ready to upload.');
      const orig = copyBtn.textContent;
      copyBtn.textContent = '✓ Copied!';
      setTimeout(() => { copyBtn.textContent = orig; }, 2500);
    }).catch(err => {
      notify('Could not copy: ' + err.message, true);
    });
  }
});
function formatPreviewTime(value) {
  const seconds = Math.max(0, Number(value) || 0);
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`;
}
$('crop-play-toggle').addEventListener('click', async () => {
  const video = $('crop-source-video');
  if (video.paused) {
    try { await video.play(); $('crop-play-toggle').textContent = 'Ⅱ Pause'; }
    catch { notify('Browser could not play this preview file.', true); }
  } else { video.pause(); $('crop-play-toggle').textContent = '▶ Play'; }
});
$('crop-source-video').addEventListener('loadeddata', renderDualCropPreview);
$('crop-source-video').addEventListener('seeked', renderDualCropPreview);
$('header-title')?.addEventListener('input', renderDualCropPreview);
$('sub-header')?.addEventListener('input', renderDualCropPreview);
$('hide-header-pill')?.addEventListener('change', renderDualCropPreview);
$('crop-source-video').addEventListener('timeupdate', () => {
  const video = $('crop-source-video');
  if (video.duration) $('crop-player-seek').value = String(Math.round(video.currentTime / video.duration * 1000));
  $('crop-player-time').textContent = `${formatPreviewTime(video.currentTime)} / ${formatPreviewTime(video.duration)}`;
  renderDualCropPreview();
});
$('crop-source-video').addEventListener('play', () => {
  $('crop-play-toggle').textContent = 'Ⅱ Pause';
  const tick = () => {
    renderDualCropPreview();
    if (!$('crop-source-video').paused) cropPreviewAnimation = requestAnimationFrame(tick);
  };
  if (cropPreviewAnimation) cancelAnimationFrame(cropPreviewAnimation);
  cropPreviewAnimation = requestAnimationFrame(tick);
});
$('crop-source-video').addEventListener('pause', () => {
  $('crop-play-toggle').textContent = '▶ Play';
  if (cropPreviewAnimation) cancelAnimationFrame(cropPreviewAnimation);
  renderDualCropPreview();
});
$('crop-player-seek').addEventListener('input', event => {
  const video = $('crop-source-video');
  if (video.duration) video.currentTime = video.duration * Number(event.target.value) / 1000;
});
$('crop-source-stage').addEventListener('pointerdown', cropBoxPointerDown);
$('crop-source-stage').addEventListener('pointermove', cropBoxPointerMove);
$('crop-source-stage').addEventListener('pointerup', cropBoxPointerUp);
$('crop-source-stage').addEventListener('pointercancel', cropBoxPointerUp);

const outputCanvas = $('dual-output-preview');
if (outputCanvas) {
  outputCanvas.addEventListener('pointerdown', onCanvasPointerDown);
  outputCanvas.addEventListener('pointermove', onCanvasPointerMove);
  outputCanvas.addEventListener('pointerup', onCanvasPointerUp);
  outputCanvas.addEventListener('pointercancel', onCanvasPointerUp);
  outputCanvas.addEventListener('wheel', onCanvasWheel, { passive: false });
}

// Preset Split Buttons
document.querySelectorAll('[data-preset-ratio]').forEach(btn => {
  btn.addEventListener('click', () => {
    const val = Number(btn.dataset.presetRatio);
    setInput('split-ratio', val);
    document.querySelectorAll('[data-preset-ratio]').forEach(b => b.classList.toggle('active', b === btn));
    updateEditorReadouts();
    renderCropRegions();
    renderDualCropPreview();
    notify(`Split layout set to ${val}/${100 - val}`);
  });
});

// Interactive 9:16 Framing Control Pad Handlers
$('select-top-panel-btn')?.addEventListener('click', () => setActiveCropRegion('top'));
$('select-bottom-panel-btn')?.addEventListener('click', () => setActiveCropRegion('bottom'));

$('nudge-left')?.addEventListener('click', () => alignActiveRegion('left', null));
$('nudge-center-x')?.addEventListener('click', () => alignActiveRegion('center', null));
$('nudge-right')?.addEventListener('click', () => alignActiveRegion('right', null));
$('nudge-top')?.addEventListener('click', () => alignActiveRegion(null, 'top'));
$('nudge-center-y')?.addEventListener('click', () => alignActiveRegion(null, 'middle'));
$('nudge-bottom')?.addEventListener('click', () => alignActiveRegion(null, 'bottom'));

$('zoom-out-btn')?.addEventListener('click', () => zoomActiveRegion(1.10));
$('zoom-in-btn')?.addEventListener('click', () => zoomActiveRegion(0.90));
$('panel-zoom-slider')?.addEventListener('input', event => setZoomFromSlider(Number(event.target.value)));

$('quick-match-aspect')?.addEventListener('click', () => {
  fitPanelAspect(activeCropRegion);
  notify(`📐 ${activeCropRegion.toUpperCase()} box matched to exact 9:16 panel aspect ratio.`);
});

$('quick-center-face')?.addEventListener('click', () => {
  $('ai-auto-face-btn')?.click();
});

$('quick-fit-gameplay')?.addEventListener('click', () => {
  setActiveCropRegion('bottom');
  fitPanelAspect('bottom');
  notify('🎮 Gameplay box fitted to 9:16 vertical panel.');
});

$('quick-reset-active')?.addEventListener('click', () => {
  cropRegions[activeCropRegion] = { ...CROP_REGION_DEFAULTS[activeCropRegion] };
  fitPanelAspect(activeCropRegion);
  renderCropRegions();
  renderDualCropPreview();
  notify(`↺ ${activeCropRegion.toUpperCase()} box was reset.`);
});

// Keyboard Arrow Nudging for active crop box
window.addEventListener('keydown', event => {
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) return;
  const currentLayout = getInput('layout');
  if (currentLayout !== 'dual_region_split' && currentLayout !== 'floating_pip') return;
  const region = cropRegions[activeCropRegion];
  if (!region) return;

  const step = event.shiftKey ? 0.04 : 0.01;
  let handled = false;

  if (event.key === 'ArrowLeft') {
    region.x = clamp(region.x - step, 0, 1 - region.w);
    handled = true;
  } else if (event.key === 'ArrowRight') {
    region.x = clamp(region.x + step, 0, 1 - region.w);
    handled = true;
  } else if (event.key === 'ArrowUp') {
    region.y = clamp(region.y - step, 0, 1 - region.h);
    handled = true;
  } else if (event.key === 'ArrowDown') {
    region.y = clamp(region.y + step, 0, 1 - region.h);
    handled = true;
  }

  if (handled) {
    event.preventDefault();
    renderCropRegions();
    renderDualCropPreview();
  }
});
// Crop Region Mode Selection (Both / Top / Bottom)
document.querySelectorAll('[data-crop-mode]').forEach(button => {
  button.addEventListener('click', () => setCropRegionMode(button.dataset.cropMode));
});

// Direct Freeform Width & Height Sliders
$('box-width-slider')?.addEventListener('input', event => {
  const reg = cropRegions[activeCropRegion];
  if (!reg) return;
  const w = clamp(Number(event.target.value) / 100, 0.05, 1.0);
  reg.w = w;
  reg.x = clamp(reg.x, 0, 1 - w);
  const readout = $('box-width-val');
  if (readout) readout.textContent = Math.round(w * 100) + '%';
  renderCropRegions();
});

$('box-height-slider')?.addEventListener('input', event => {
  const reg = cropRegions[activeCropRegion];
  if (!reg) return;
  const h = clamp(Number(event.target.value) / 100, 0.05, 1.0);
  reg.h = h;
  reg.y = clamp(reg.y, 0, 1 - h);
  const readout = $('box-height-val');
  if (readout) readout.textContent = Math.round(h * 100) + '%';
  renderCropRegions();
});

$('crop-fill-panel')?.addEventListener('change', renderDualCropPreview);

document.querySelectorAll('[data-region-tab]').forEach(button => button.addEventListener('click', () => setActiveCropRegion(button.dataset.regionTab)));
$('reset-dual-regions').addEventListener('click', () => { resetDualCropRegions(); notify('Both mouse crop boxes were reset.'); });
$('draw-new-region').addEventListener('click', () => {
  forceDrawCropRegion = true;
  $('draw-new-region').classList.add('armed');
  notify(`Drag on the source video to draw a new ${activeCropRegion.toUpperCase()} crop box.`);
});
window.addEventListener('resize', () => { sizeCropPreviewStage(); renderDualCropPreview(); });

$('video-urls').addEventListener('input', () => {
  sourcePreviewRequestId++; // Ignore any in-flight response for the previous URL.
  const urls = $('video-urls').value.split(/\r?\n/).map(v => v.trim()).filter(Boolean);
  const count = urls.length;
  $('url-counter').textContent = `${count} URL${count === 1 ? '' : 's'} added`;
  window.clearTimeout(sourcePreviewTimer);
  if (!urls.length) {
    sourcePreviewRequestId++;
    sourcePreviewData = null;
    $('source-preview-panel').classList.add('hidden');
    $('source-preview-player').pause();
    $('source-preview-player').removeAttribute('src');
    $('source-preview-player').load();
    $('crop-source-video').pause();
    return;
  }
  if (!looksLikeYouTubeUrl(urls[0])) { $('source-preview-panel').classList.add('hidden'); $('source-preview-player').pause(); $('source-preview-player').classList.add('hidden'); return; }
  $('source-preview-player').pause();
  $('source-preview-player').classList.add('hidden');
  setSourcePreviewStatus('loading', 'YouTube link detected · preview will start automatically', 'ClipForge will find a highlight and download a 10-second source sample.');
  sourcePreviewTimer = window.setTimeout(() => requestSourcePreview(0), 950);
});

document.querySelectorAll('.mode-btn').forEach(button => button.addEventListener('click', () => {
  currentMode = button.dataset.mode;
  document.querySelectorAll('.mode-btn').forEach(b => b.classList.toggle('active', b === button));
  $('manual-fields').classList.toggle('hidden', currentMode !== 'manual');
}));
$('advanced-toggle').addEventListener('click', () => {
  const expanded = $('advanced-toggle').getAttribute('aria-expanded') === 'true';
  $('advanced-toggle').setAttribute('aria-expanded', String(!expanded));
  $('advanced-content').classList.toggle('hidden', expanded);
});
$('reset-settings').addEventListener('click', () => { applyConfig(DEFAULTS); notify('Clip settings reset to recommended defaults.'); });

function assetThumb(item) {
  if (item.kind === 'image' || item.kind === 'gif') return `${item.url}?inline=1`;
  if (item.kind === 'video') {
    const base = item.name.replace(/_(YouTube_Shorts|Shorts_Full_Blur|Instagram_Reels|TikTok|Wide_16x9)\.mp4$/i, '');
    const thumb = outputItems.find(candidate => candidate.name === `${base}_thumbnail.jpg`);
    if (thumb) return `${thumb.url}?inline=1`;
  }
  return null;
}
function assetCard(item, large = false) {
  const thumb = assetThumb(item);
  let preview = thumb ? `<img src="${esc(thumb)}" alt="${esc(item.name)}" loading="lazy">` : `<span class="type-icon">${item.kind === 'video' ? '▶' : item.kind === 'text' ? '≡' : '✧'}</span>`;
  if (item.kind === 'video' && !thumb) preview = `<video src="${esc(item.url)}?inline=1" muted preload="metadata"></video>`;
  const previewBtn = item.kind === 'video' ? `<a href="${esc(item.url)}?inline=1" target="_blank" rel="noopener">Preview ▶</a>` : '';
  const downloadBtn = `<a href="${esc(item.url)}" download>Download ↓</a>`;
  const deleteBtn = `<button type="button" class="btn-delete" data-delete-name="${esc(item.name)}">Delete ✕</button>`;

  let viralBadge = '';
  let copyMetaBtn = '';
  let titleSnippet = '';
  if (item.kind === 'video') {
    const score = item.meta?.score || '95/100 🔥';
    viralBadge = `<span class="virality-pill" title="AI Viral Score">${esc(score)}</span>`;
    if (item.meta?.copy_text) {
      copyMetaBtn = `<button type="button" class="btn-copy-meta" data-copy-meta="${esc(item.meta.copy_text)}">📋 Copy Title & Tags</button>`;
    }
    if (item.meta?.title) {
      titleSnippet = `<div class="asset-title-snippet" title="${esc(item.meta.title)}">${esc(item.meta.title)}</div>`;
    }
  }

  return `<article class="${large ? 'library-card' : 'asset-card'}"><div class="asset-thumb">${preview}${viralBadge}</div><div class="asset-info">${titleSnippet}<div class="asset-name" title="${esc(item.name)}">${esc(item.name)}</div><div class="asset-meta"><span>${esc(item.kind.toUpperCase())}</span><span>${esc(item.size_label)}</span></div><div class="asset-actions">${previewBtn}${downloadBtn}${copyMetaBtn}${deleteBtn}</div></div></article>`;
}

let pendingDeleteTimeout = null;
let pendingDeleteBtn = null;

async function deleteOutputItem(name, btn = null) {
  if (!name) return;
  const card = btn ? btn.closest('article, .asset-card, .library-card') : null;
  if (card) {
    card.style.transition = 'opacity 0.2s ease, transform 0.2s ease';
    card.style.opacity = '0.35';
    card.style.transform = 'scale(0.97)';
  }
  if (btn) {
    btn.disabled = true;
    btn.textContent = 'Deleting…';
  }
  try {
    const res = await fetch(`/api/outputs/${encodeURIComponent(name)}`, { method: 'DELETE' });
    if (!res.ok) throw new Error('Could not delete file');
    notify(`Deleted ${name}`);
    if (card) card.remove();
    await loadOutputs();
  } catch (err) {
    if (card) {
      card.style.opacity = '1';
      card.style.transform = 'none';
    }
    if (btn) {
      btn.disabled = false;
      btn.textContent = 'Delete ✕';
      delete btn.dataset.confirmDelete;
      btn.classList.remove('btn-delete-confirm');
    }
    notify(err.message, true);
  }
}

document.addEventListener('click', (event) => {
  const btn = event.target.closest('[data-delete-name]');
  if (!btn) return;
  event.preventDefault();
  event.stopPropagation();
  const name = btn.dataset.deleteName;

  // Two-click inline confirmation (No blocking browser popups)
  if (btn.dataset.confirmDelete === 'true') {
    clearTimeout(pendingDeleteTimeout);
    pendingDeleteBtn = null;
    deleteOutputItem(name, btn);
  } else {
    if (pendingDeleteBtn && pendingDeleteBtn !== btn) {
      pendingDeleteBtn.textContent = 'Delete ✕';
      delete pendingDeleteBtn.dataset.confirmDelete;
      pendingDeleteBtn.classList.remove('btn-delete-confirm');
    }
    btn.dataset.confirmDelete = 'true';
    btn.classList.add('btn-delete-confirm');
    btn.textContent = 'Confirm? ✕';
    pendingDeleteBtn = btn;
    clearTimeout(pendingDeleteTimeout);
    pendingDeleteTimeout = setTimeout(() => {
      btn.textContent = 'Delete ✕';
      delete btn.dataset.confirmDelete;
      btn.classList.remove('btn-delete-confirm');
      pendingDeleteBtn = null;
    }, 3500);
  }
});

let clearAllTimer = null;
$('clear-all-outputs')?.addEventListener('click', async (e) => {
  e.preventDefault();
  const btn = $('clear-all-outputs');
  if (btn.dataset.confirming === 'true') {
    btn.textContent = 'Deleting all…';
    btn.disabled = true;
    try {
      const res = await fetch('/api/outputs', { method: 'DELETE' });
      if (!res.ok) throw new Error('Could not clear outputs');
      notify('All media files deleted.');
      const grid = $('library-grid');
      if (grid) grid.innerHTML = '<div class="empty-state">No files in this category yet.</div>';
      const recent = $('recent-assets');
      if (recent) recent.innerHTML = '<div class="empty-state">Your generated clips and thumbnails will appear here.</div>';
      await loadOutputs();
    } catch (err) {
      notify(err.message, true);
    } finally {
      btn.disabled = false;
      btn.textContent = '🗑 Delete all media';
      delete btn.dataset.confirming;
    }
  } else {
    btn.dataset.confirming = 'true';
    btn.textContent = '⚠️ Click again to DELETE ALL';
    clearTimeout(clearAllTimer);
    clearAllTimer = setTimeout(() => {
      btn.textContent = '🗑 Delete all media';
      delete btn.dataset.confirming;
    }, 4000);
  }
});

let clearHistoryTimer = null;
$('clear-all-history')?.addEventListener('click', async (e) => {
  e.preventDefault();
  const btn = $('clear-all-history');
  if (btn.dataset.confirming === 'true') {
    btn.textContent = 'Clearing…';
    btn.disabled = true;
    try {
      const res = await fetch('/api/history', { method: 'DELETE' });
      if (!res.ok) throw new Error('Could not clear history');
      notify('Job history cleared.');
      const histList = $('history-list');
      if (histList) histList.innerHTML = '<div class="empty-state">No job history recorded yet.</div>';
      await loadHistory();
    } catch (err) {
      notify(err.message, true);
    } finally {
      btn.disabled = false;
      btn.textContent = '🗑 Clear history';
      delete btn.dataset.confirming;
    }
  } else {
    btn.dataset.confirming = 'true';
    btn.textContent = '⚠️ Click again to clear history';
    clearTimeout(clearHistoryTimer);
    clearHistoryTimer = setTimeout(() => {
      btn.textContent = '🗑 Clear history';
      delete btn.dataset.confirming;
    }, 4000);
  }
});

async function loadOutputs() {
  try {
    const response = await fetch('/api/outputs');
    if (!response.ok) throw new Error('Could not load outputs.');
    outputItems = await response.json();
    $('library-count').textContent = outputItems.length;
    $('stat-assets').textContent = outputItems.length;
    $('stat-videos').textContent = outputItems.filter(item => item.kind === 'video').length;
    $('library-total').textContent = `${outputItems.length} item${outputItems.length === 1 ? '' : 's'}`;
    renderRecent();
    renderLibrary();
  } catch (error) { console.warn(error); }
}
function renderRecent() {
  const selected = outputItems.filter(item => item.kind === 'video' || item.kind === 'image' || item.kind === 'gif').slice(0, 4);
  $('recent-assets').innerHTML = selected.length ? selected.map(item => assetCard(item)).join('') : '<div class="empty-state">Your generated clips and thumbnails will appear here.</div>';
}
function renderLibrary() {
  const items = currentFilter === 'all' ? outputItems : outputItems.filter(item => item.kind === currentFilter);
  $('library-grid').innerHTML = items.length ? items.map(item => assetCard(item, true)).join('') : '<div class="empty-state">No files in this category yet.</div>';
}
document.querySelectorAll('.filter-tab').forEach(button => button.addEventListener('click', () => {
  currentFilter = button.dataset.filter;
  document.querySelectorAll('.filter-tab').forEach(b => b.classList.toggle('active', b === button));
  renderLibrary();
}));
$('refresh-outputs').addEventListener('click', loadOutputs);

async function loadSystem() {
  try {
    const response = await fetch('/api/system');
    systemInfo = await response.json();
    const mandatory = [systemInfo.ffmpeg, systemInfo.ffprobe, systemInfo.yt_dlp];
    const ready = mandatory.every(item => item?.available);
    setStatus(ready ? 'Tools ready' : 'Setup required', ready);
    $('stat-caption').textContent = systemInfo.whisper.available ? 'Ready' : 'Setup';
    $('stat-caption-sub').textContent = systemInfo.whisper.available ? 'Whisper transcription' : 'Install faster-whisper';
    $('stat-ffmpeg').textContent = systemInfo.ffmpeg.available ? 'Ready' : 'Setup';
    $('stat-ffmpeg-sub').textContent = systemInfo.ffmpeg.available && systemInfo.ffprobe.available ? 'FFmpeg + FFprobe' : 'FFmpeg tools missing';
    const rows = [
      ['FFmpeg', systemInfo.ffmpeg, 'Video rendering and audio extraction'],
      ['FFprobe', systemInfo.ffprobe, 'Media stream inspection'],
      ['yt-dlp', systemInfo.yt_dlp, 'YouTube source retrieval'],
      ['faster-whisper', systemInfo.whisper, 'Speech recognition and word timing'],
      ['Indic transliteration', systemInfo.indic_transliteration, 'Roman Hindi / Hinglish captions']
    ];
    $('readiness-list').innerHTML = rows.map(([name, info]) => `<div class="readiness-item"><span class="readiness-mark ${info.available ? '' : 'missing'}">${info.available ? '✓' : '!'}</span><span>${esc(name)}</span><b class="readiness-status ${info.available ? 'ready' : 'missing'}">${info.available ? 'READY' : 'MISSING'}</b></div>`).join('');
    $('environment-list').innerHTML = rows.map(([name, info, note]) => `<div class="environment-row"><span class="${info.available ? '' : 'missing'}">${info.available ? '✓' : '!'}</span><div><b>${esc(name)}</b><small>${esc(note)}</small></div><em class="${info.available ? '' : 'missing'}">${info.available ? 'Available' : 'Not installed'}</em></div>`).join('');
  } catch (error) {
    setStatus('API connection issue', false);
    $('readiness-list').innerHTML = '<div class="readiness-item">Could not inspect local tools.</div>';
  }
}
$('refresh-system').addEventListener('click', loadSystem);
$('refresh-system-2').addEventListener('click', loadSystem);
function renderEnvironment() {
  if (!systemInfo) loadSystem();
}

async function loadHistory() {
  try {
    const response = await fetch('/api/history');
    const rows = await response.json();
    if (!rows.length) { $('history-list').innerHTML = '<div class="empty-state">No job history recorded yet.</div>'; return; }
    const sorted = rows.slice().reverse();
    $('history-list').innerHTML = `<div class="history-row"><span class="history-head">CREATED</span><span class="history-head">SOURCE</span><span class="history-head">PLATFORM</span><span class="history-head">LENGTH</span></div>` + sorted.map(item => `<div class="history-row"><span>${esc(item.timestamp || '')}</span><span title="${esc(item.url || '')}">${esc(shortUrl(item.url || 'Unknown source'))}</span><b class="platform-label">${esc(item.platform || '')}</b><span>${Number(item.duration_seconds || 0)} sec</span></div>`).join('');
  } catch (error) { $('history-list').innerHTML = '<div class="empty-state">Could not load history.</div>'; }
}
function shortUrl(url) { try { const parsed = new URL(url); return parsed.hostname + parsed.pathname.slice(0, 20); } catch { return url.slice(0, 35); } }
$('refresh-history').addEventListener('click', loadHistory);

async function startJob() {
  const urls = $('video-urls').value.split(/\r?\n/).map(url => url.trim()).filter(Boolean);
  if (!urls.length) { notify('Paste a YouTube URL before generating clips.', true); return; }
  let settings;
  try { settings = collectConfig(); } catch (error) { notify(error.message, true); return; }
  if (!Object.values(settings.platforms).some(Boolean)) { notify('Choose at least one export destination.', true); return; }
  const button = $('generate-button');
  button.disabled = true;
  button.innerHTML = '<span class="button-spark">◌</span><span>Adding to queue…</span>';
  try {
    const response = await fetch('/api/jobs', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ urls, settings }) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Could not start the job.');
    currentJobId = data.id;
    $('job-panel').classList.remove('hidden');
    $('job-results').classList.add('hidden');
    $('job-title').textContent = urls.length > 1 ? `Processing ${urls.length} source videos` : 'Processing your video';
    $('job-stage').textContent = data.stage;
    $('job-panel').scrollIntoView({ behavior: 'smooth', block: 'start' });
    renderJob(data);
    if (pollingHandle) clearInterval(pollingHandle);
    pollingHandle = setInterval(pollJob, 1400);
    pollJob();
  } catch (error) { notify(error.message, true); }
  finally { button.disabled = false; button.innerHTML = '<span class="button-spark">✦</span><span>Generate clips</span><span class="button-arrow">→</span>'; }
}
$('generate-button').addEventListener('click', startJob);

function renderJob(job) {
  const status = job.status || 'queued';
  $('job-stage').textContent = job.stage || 'Working…';
  $('job-progress-bar').style.width = `${job.progress || 0}%`;
  $('job-progress-label').textContent = `${job.progress || 0}% complete`;
  $('job-time-label').textContent = status === 'completed' ? 'Finished' : status === 'failed' ? 'Stopped with an error' : status === 'queued' ? 'Waiting in queue' : 'Processing';
  $('job-status').textContent = status.toUpperCase();
  $('job-status').className = `job-status ${status}`;
  $('job-log').innerHTML = (job.logs || []).map(line => `<div class="log-line">${esc(line)}</div>`).join('') || '<div class="log-line muted">Waiting for pipeline output…</div>';
  $('job-log').scrollTop = $('job-log').scrollHeight;
  if (status === 'completed' || status === 'failed') {
    if (pollingHandle) clearInterval(pollingHandle);
    pollingHandle = null;
    if (status === 'completed') {
      $('job-results').classList.remove('hidden');
      $('job-results').innerHTML = (job.outputs || []).map(file => `<a class="job-result-link" href="${esc(file.url)}">↓ ${esc(file.name)}</a>`).join('') || '<span class="inline-note">Completed, but no output files were found. Check the log.</span>';
      loadOutputs();
      loadHistory();
    } else {
      $('job-results').classList.remove('hidden');
      $('job-results').innerHTML = `<span class="error-banner">${esc(job.error || 'The job failed. Review the log above.')}</span>`;
    }
  }
}
async function pollJob() {
  if (!currentJobId) return;
  try {
    const response = await fetch(`/api/jobs/${encodeURIComponent(currentJobId)}`);
    if (!response.ok) throw new Error('Could not read job status.');
    const data = await response.json();
    renderJob(data);
  } catch (error) { console.warn(error); }
}

async function saveConfig() {
  try {
    const config = collectConfig();
    config.captions.model = getInput('setting-model') || config.captions.model;
    config.captions.device = getInput('setting-device') || 'cpu';
    config.captions.compute_type = getInput('setting-compute') || 'int8';
    config.captions.beam_size = Number(getInput('setting-beam') || 1);
    config.youtube_auth = {
      ...(config.youtube_auth || {}),
      mode: getInput('setting-yt-auth-mode') || 'none',
      browser: getInput('setting-yt-auth-browser') || 'firefox',
      cookies_file: config.youtube_auth?.cookies_file || 'cookies.txt'
    };
    const response = await fetch('/api/config', { method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify({config}) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Could not save settings.');
    applyConfig(data.config);
    notify('Your defaults have been saved.');
  } catch (error) { notify(error.message, true); }
}

$('cookies-file-upload')?.addEventListener('change', async event => {
  const file = event.target.files?.[0];
  if (!file) return;
  try {
    const text = await file.text();
    const response = await fetch('/api/youtube-cookies', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content: text })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Could not save cookies.txt');
    applyConfig(data.config);
    notify('✓ cookies.txt saved locally! Age-restricted YouTube videos can now be previewed and clipped.');
  } catch (error) {
    notify(error.message || 'Failed to upload cookies.txt', true);
  } finally {
    event.target.value = '';
  }
});

$('clear-cookies-btn')?.addEventListener('click', async () => {
  try {
    const response = await fetch('/api/youtube-cookies', { method: 'DELETE' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Could not remove cookies.');
    applyConfig(data.config);
    notify('Saved YouTube cookies removed.');
  } catch (error) {
    notify(error.message || 'Failed to clear cookies.', true);
  }
});
$('setting-device').addEventListener('change', () => {
  const device = getInput('setting-device');
  if (device === 'cuda' && getInput('setting-compute') === 'int8') setInput('setting-compute', 'float16');
  if (device === 'cpu' && getInput('setting-compute') === 'float16') setInput('setting-compute', 'int8');
  if (device === 'auto') setInput('setting-compute', 'default');
});

$('save-config').addEventListener('click', saveConfig);

$('flow-open').addEventListener('click', () => $('flow-modal').classList.remove('hidden'));
$('flow-close').addEventListener('click', () => $('flow-modal').classList.add('hidden'));
$('flow-modal').addEventListener('click', (event) => { if (event.target === $('flow-modal')) $('flow-modal').classList.add('hidden'); });
document.addEventListener('keydown', event => { if (event.key === 'Escape') $('flow-modal').classList.add('hidden'); });

let cancelJobTimer = null;
$('cancel-job-btn')?.addEventListener('click', async (e) => {
  e.preventDefault();
  const btn = $('cancel-job-btn');
  if (btn.dataset.confirming === 'true') {
    btn.textContent = 'Cancelling…';
    btn.disabled = true;
    try {
      if (currentJobId) {
        await fetch(`/api/jobs/${encodeURIComponent(currentJobId)}`, { method: 'DELETE' });
      }
      await fetch('/api/jobs/queue', { method: 'DELETE' });
      if (pollingHandle) clearInterval(pollingHandle);
      pollingHandle = null;
      $('job-status').textContent = 'CANCELLED';
      $('job-status').className = 'job-status failed';
      $('job-stage').textContent = 'Cancelled by user';
      notify('Job cancelled and queue cleared.');
    } catch (err) {
      notify(err.message, true);
    } finally {
      btn.disabled = false;
      btn.textContent = '✕ Cancel / Clear Queue';
      delete btn.dataset.confirming;
    }
  } else {
    btn.dataset.confirming = 'true';
    btn.textContent = '⚠️ Click again to Cancel';
    clearTimeout(cancelJobTimer);
    cancelJobTimer = setTimeout(() => {
      btn.textContent = '✕ Cancel / Clear Queue';
      delete btn.dataset.confirming;
    }, 4000);
  }
});

async function loadPhoneAccess() {
  try {
    const res = await fetch('/api/phone-access');
    if (!res.ok) return;
    const data = await res.json();
    const pill = $('phone-access-btn');
    if (pill) {
      const live = data.tunnel_status === 'running' && Boolean(data.public_url);
      pill.classList.toggle('live', live);
      pill.innerHTML = `<span class="status-dot" id="phone-dot"></span><span>${live ? '📱 Phone Live' : '📱 Phone link'}</span>`;
    }
    if ($('phone-public-url')) $('phone-public-url').value = data.public_url || '';
    if ($('phone-lan-url')) $('phone-lan-url').value = data.lan_url || '';
    if ($('phone-pin-input') && document.activeElement !== $('phone-pin-input')) {
      $('phone-pin-input').value = data.pin || '';
    }
    if ($('phone-qr-box')) {
      $('phone-qr-box').innerHTML = data.qr_svg || '<span class="inline-note">Start tunnel to show QR</span>';
    }
    if ($('phone-tunnel-status')) {
      const msg = data.tunnel_status === 'running'
        ? 'Live HTTPS domain active — scan QR or open link on your phone.'
        : data.tunnel_status === 'starting'
          ? 'Starting Cloudflare HTTPS tunnel… refresh in 2s.'
          : data.tunnel_error || 'Tunnel stopped. Click Start / Refresh Domain.';
      $('phone-tunnel-status').textContent = msg;
    }
    if (data.tunnel_status === 'starting') {
      window.setTimeout(loadPhoneAccess, 3500);
    }
  } catch (err) { console.warn(err); }
}

$('phone-access-btn')?.addEventListener('click', () => {
  $('phone-modal')?.classList.remove('hidden');
  loadPhoneAccess();
});
$('phone-close')?.addEventListener('click', () => $('phone-modal')?.classList.add('hidden'));
$('phone-modal')?.addEventListener('click', (event) => {
  if (event.target === $('phone-modal')) $('phone-modal').classList.add('hidden');
});
$('copy-phone-url')?.addEventListener('click', async () => {
  const val = $('phone-public-url')?.value?.trim();
  if (!val) return;
  try { await navigator.clipboard.writeText(val); notify('Phone HTTPS domain copied!'); } catch (_) {}
});
$('copy-lan-url')?.addEventListener('click', async () => {
  const val = $('phone-lan-url')?.value?.trim();
  if (!val) return;
  try { await navigator.clipboard.writeText(val); notify('Wi-Fi link copied!'); } catch (_) {}
});
$('start-phone-tunnel')?.addEventListener('click', async () => {
  const btn = $('start-phone-tunnel');
  btn.disabled = true;
  btn.textContent = 'Starting…';
  try {
    const res = await fetch('/api/phone-access/start', { method: 'POST' });
    if (res.ok) await loadPhoneAccess();
  } finally {
    btn.disabled = false;
    btn.textContent = '⚡ Start / Refresh Domain';
  }
});
$('stop-phone-tunnel')?.addEventListener('click', async () => {
  await fetch('/api/phone-access/stop', { method: 'POST' });
  await loadPhoneAccess();
});
$('save-phone-pin')?.addEventListener('click', async () => {
  const pin = ($('phone-pin-input')?.value || '').trim();
  const res = await fetch('/api/auth/pin', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ pin })
  });
  const data = await res.json();
  if (!res.ok) { notify(data.detail || 'Invalid PIN', true); return; }
  notify(`Phone PIN updated to ${data.pin}`);
  await loadPhoneAccess();
});
$('regen-phone-pin')?.addEventListener('click', async () => {
  const res = await fetch('/api/auth/pin', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ regenerate: true })
  });
  if (res.ok) {
    await loadPhoneAccess();
    notify('Generated new random 6-digit PIN.');
  }
});

$('auth-form')?.addEventListener('submit', async (event) => {
  event.preventDefault();
  const errBox = $('auth-error');
  errBox?.classList.add('hidden');
  const pin = ($('auth-pin-input')?.value || '').trim();
  const btn = $('auth-submit-btn');
  if (btn) btn.disabled = true;
  try {
    const res = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pin })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Wrong PIN');
    document.getElementById('auth-boot-hide')?.remove();
    $('auth-gate')?.classList.add('hidden');
    await bootWorkspace();
  } catch (err) {
    if (errBox) {
      errBox.textContent = err.message || 'Authentication failed';
      errBox.classList.remove('hidden');
    }
  } finally {
    if (btn) btn.disabled = false;
  }
});

async function bootWorkspace() {
  try {
    const response = await fetch('/api/config');
    const config = await response.json();
    applyConfig(config);
  } catch (error) { applyConfig(DEFAULTS); }
  const initialSourceUrl = firstYouTubeUrl();
  if (looksLikeYouTubeUrl(initialSourceUrl)) requestSourcePreview(0);
  await Promise.all([loadSystem(), loadOutputs(), loadPhoneAccess()]);
  window.setInterval(loadPhoneAccess, 25000);
  loadHistory();

  try {
    const activeRes = await fetch('/api/jobs/active');
    if (activeRes.ok) {
      const activeJob = await activeRes.json();
      if (activeJob && (activeJob.status === 'running' || activeJob.status === 'queued')) {
        currentJobId = activeJob.id;
        $('job-panel').classList.remove('hidden');
        renderJob(activeJob);
        if (pollingHandle) clearInterval(pollingHandle);
        pollingHandle = setInterval(pollJob, 1400);
      }
    }
  } catch (_) {}
}

async function init() {
  try {
    const authRes = await fetch('/api/auth/status');
    if (authRes.ok) {
      const auth = await authRes.json();
      if (!auth.authenticated) {
        $('auth-gate')?.classList.remove('hidden');
        $('auth-pin-input')?.focus();
        return;
      }
    }
  } catch (_) {}
  await bootWorkspace();
}
init();
