import React, {useState} from 'react';
import {ImagePlus, ImageOff} from 'lucide-react';
import {record} from './api';
import {MAX_WALLPAPER_DATA_LENGTH, WALLPAPER_TRANSPARENCY_MIN} from './appearance';
import river from './wallpapers/river.webp';
import city from './wallpapers/city.webp';
import deer from './wallpapers/deer.webp';

const wallpapers = [
  {id: 'river', label: 'Река и сопки', src: river},
  {id: 'city', label: 'Набережная', src: city},
  {id: 'deer', label: 'Косуля у воды', src: deer},
];
const inputTypes = ['image/jpeg', 'image/png', 'image/webp'];

async function readCustomWallpaper(file) {
  if (!inputTypes.includes(file.type)) throw new Error('Выберите фото в JPG, PNG или WebP.');
  if (file.size > 12 * 1024 * 1024) throw new Error('Выберите фото до 12 МБ.');

  const header = new Uint8Array(await file.slice(0, 12).arrayBuffer());
  const startsWith = (bytes, offset = 0) => bytes.every((byte, index) => byte === header[offset + index]);
  const matchesType = {
    'image/jpeg': startsWith([0xff, 0xd8, 0xff]),
    'image/png': startsWith([137, 80, 78, 71, 13, 10, 26, 10]),
    'image/webp': startsWith([82, 73, 70, 70]) && startsWith([87, 69, 66, 80], 8),
  };
  if (!matchesType[file.type]) throw new Error('Файл не распознан как фото в JPG, PNG или WebP.');

  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const scale = Math.min(1, 1200 / Math.max(image.naturalWidth, image.naturalHeight));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    const context = canvas.getContext('2d', {alpha: false});
    context.fillStyle = '#ffffff';
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    const photo = canvas.toDataURL('image/jpeg', .77);
    if (!photo.startsWith('data:image/jpeg;base64,') || photo.length > MAX_WALLPAPER_DATA_LENGTH) {
      throw new Error('Фото слишком детализировано. Выберите файл меньшего размера.');
    }
    return photo;
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function WallpaperBackdrop({value, workspace = false}) {
  const src = value.wallpaper === 'custom' ? value.customWallpaper
    : wallpapers.find(item => item.id === value.wallpaper)?.src;
  if (!src || value.wallpaperTransparency === 100) return null;
  return <img className={workspace ? "wallpaper-backdrop workspace-wallpaper" : "wallpaper-backdrop"}
    alt="" aria-hidden="true" src={src}
    style={{opacity: (100 - value.wallpaperTransparency) / 100}} />;
}

export default function WallpaperSettings({draft, setDraft, busy, onBusy}) {
  const [error, setError] = useState('');
  const choices = [
    {id: 'none', label: 'Без фона'},
    ...wallpapers,
    ...(draft.customWallpaper ? [{id: 'custom', label: 'Своё фото', src: draft.customWallpaper}] : []),
  ];

  async function upload(event) {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    setError('');
    onBusy(true);
    try {
      const photo = await readCustomWallpaper(file);
      setDraft(old => ({...old, wallpaper: 'custom', customWallpaper: photo}));
      record('appearance', 'wallpaper', 'decoded');
    } catch (failure) {
      setError(failure instanceof DOMException ? 'Не удалось прочитать фото. Выберите другой файл.' : failure.message);
      record('appearance', 'wallpaper', 'invalid');
    } finally {
      onBusy(false);
    }
  }

  return <fieldset disabled={busy}>
    <legend>Фон главного экрана</legend>
    <div className="wallpaper-choices">
      {choices.map(({id, src, label}) => <button key={id} type="button" aria-pressed={draft.wallpaper === id}
        onClick={() => setDraft(old => ({...old, wallpaper: id}))}>
        {src ? <img src={src} alt="" /> : <span className="wallpaper-empty"><ImageOff size={19} aria-hidden="true" /></span>}
        <span>{label}</span>
      </button>)}
    </div>
    <label className="button wallpaper-upload">
      <ImagePlus size={17} aria-hidden="true" />
      {busy ? 'Читаем фото…' : draft.customWallpaper ? 'Заменить своё фото' : 'Загрузить своё фото'}
      <input type="file" accept={inputTypes.join(',')} onChange={upload} />
    </label>
    {draft.customWallpaper && <button className="wallpaper-remove" type="button"
      onClick={() => setDraft(old => ({
        ...old, customWallpaper: '', wallpaper: old.wallpaper === 'custom' ? 'none' : old.wallpaper,
      }))}>Удалить своё фото</button>}
    {error && <p className="error" role="alert">{error}</p>}
    <label className="appearance-size">Прозрачность фона <output>{draft.wallpaperTransparency}%</output>
      <input aria-label="Прозрачность фона" type="range" min={WALLPAPER_TRANSPARENCY_MIN}
        max="100" value={draft.wallpaperTransparency} disabled={draft.wallpaper === 'none'}
        onChange={event => {
          const wallpaperTransparency = Number(event.target.value);
          setDraft(old => ({...old, wallpaperTransparency}));
        }} />
    </label>
    <small>Фото хранится на этом устройстве. При 100% фон скрыт.</small>
  </fieldset>;
}
