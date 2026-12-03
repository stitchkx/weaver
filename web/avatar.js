'use strict';

// Keep a square thumbnail locally, without the original photo or its metadata.
window.roundtableAvatar = Object.freeze({
  isImage(value) {
    return typeof value === 'string' && value.length <= 6500 && /^data:image\/webp;base64,[A-Za-z0-9+/]+={0,2}$/.test(value);
  },
  async fromFile(file) {
    if (!file || !['image/png', 'image/jpeg', 'image/webp'].includes(file.type) || file.size > 8 * 1024 * 1024) {
      throw Error('请选择小于 8 MB 的 PNG、JPEG 或 WebP 图片。');
    }
    const bitmap = await createImageBitmap(file);
    try {
      const side = Math.min(bitmap.width, bitmap.height);
      const canvas = document.createElement('canvas');
      for (const size of [96, 72, 48]) {
        canvas.width = canvas.height = size;
        canvas.getContext('2d').drawImage(bitmap, (bitmap.width - side) / 2, (bitmap.height - side) / 2, side, side, 0, 0, size, size);
        const thumbnail = canvas.toDataURL('image/webp', 0.7);
        if (this.isImage(thumbnail)) return thumbnail;
      }
      throw Error('这张图片无法生成头像，请换一张。');
    } finally {
      bitmap.close();
    }
  },
});
