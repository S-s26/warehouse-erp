/**
 * frontend/src/components/BarcodeSticker.jsx
 * Renders a 100% genuine scannable ISO QR Code via `qrcode` so mobile cameras,
 * Google Lens, or the built-in Camera Scanner can read product & bin labels off screen or print.
 */
import React, { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { Copy, Download } from 'lucide-react';

export default function BarcodeSticker({ code, title, subtitle, compact = false }) {
  const value = String(code || 'N/A');
  const [qrDataUrl, setQrDataUrl] = useState('');
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let active = true;
    QRCode.toDataURL(value, {
      width: 240,
      margin: 2,
      errorCorrectionLevel: 'M',
      color: { dark: '#111827', light: '#ffffff' },
    })
      .then((url) => {
        if (active) setQrDataUrl(url);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [value]);

  const handleCopy = () => {
    navigator.clipboard?.writeText(value);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div className={`neu-card-sm bg-white/95 ${compact ? 'p-3' : 'p-4'} flex items-center gap-4 border border-slate-300/60`}>
      <div className="shrink-0 bg-white p-1.5 rounded-xl border border-slate-200">
        {qrDataUrl ? (
          <img
            src={qrDataUrl}
            alt={`Scannable QR for ${value}`}
            width={compact ? 74 : 96}
            height={compact ? 74 : 96}
            className="block rounded"
          />
        ) : (
          <div style={{ width: compact ? 74 : 96, height: compact ? 74 : 96 }} className="bg-slate-100 rounded animate-pulse" />
        )}
      </div>
      <div className="min-w-0 flex-1 space-y-1">
        {title && <div className="font-bold text-sm text-slate-900 truncate">{title}</div>}
        {subtitle && <div className="text-xs text-slate-500 truncate">{subtitle}</div>}
        <div className="inline-block px-2 py-0.5 rounded bg-slate-900 text-white font-mono text-xs tracking-wider break-all">
          {value}
        </div>
        <div className="no-print flex items-center gap-2 pt-1">
          <button type="button" onClick={handleCopy} className="text-[11px] font-bold text-[#3b5bdb] inline-flex items-center gap-1 hover:underline">
            <Copy className="w-3 h-3" /> {copied ? 'Copied!' : 'Copy'}
          </button>
          {qrDataUrl && (
            <a
              href={qrDataUrl}
              download={`QR-${value}.png`}
              className="text-[11px] font-bold text-emerald-700 inline-flex items-center gap-1 hover:underline"
            >
              <Download className="w-3 h-3" /> Save QR
            </a>
          )}
        </div>
      </div>
    </div>
  );
}
