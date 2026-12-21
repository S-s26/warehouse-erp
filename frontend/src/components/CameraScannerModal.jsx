/**
 * frontend/src/components/CameraScannerModal.jsx
 * Live Webcam / Mobile Camera QR + 1D Barcode Scanner (html5-qrcode).
 * Includes instant "Snap Photo / Scan Image" fallback that works even on non-HTTPS LAN IPs!
 */
import React, { useEffect, useId, useRef, useState } from 'react';
import { Html5Qrcode, Html5QrcodeSupportedFormats } from 'html5-qrcode';
import { Camera, ImagePlus, RefreshCw, X } from 'lucide-react';
import { playErrorBuzzer, playSuccessBeep } from '../utils/sound';

const SUPPORTED_FORMATS = [
  Html5QrcodeSupportedFormats.QR_CODE,
  Html5QrcodeSupportedFormats.CODE_128,
  Html5QrcodeSupportedFormats.CODE_39,
  Html5QrcodeSupportedFormats.EAN_13,
  Html5QrcodeSupportedFormats.EAN_8,
  Html5QrcodeSupportedFormats.UPC_A,
  Html5QrcodeSupportedFormats.UPC_E,
];

export default function CameraScannerModal({ title = 'Scan QR / Barcode', onScan, onClose }) {
  const regionId = useId().replace(/:/g, '_');
  const scannerRef = useRef(null);
  const handledRef = useRef(false);
  const [cameras, setCameras] = useState([]);
  const [selectedCamId, setSelectedCamId] = useState('');
  const [camStatus, setCamStatus] = useState('Starting camera...');
  const [camError, setCamError] = useState('');

  const stopCameraSafely = async () => {
    const inst = scannerRef.current;
    if (!inst) return;
    try {
      if (inst.isScanning) {
        await inst.stop();
      }
      await inst.clear();
    } catch {
      // Ignore cleanup race when closing quickly
    }
    scannerRef.current = null;
  };

  const handleDecoded = async (text) => {
    if (handledRef.current || !text) return;
    handledRef.current = true;
    playSuccessBeep();
    await stopCameraSafely();
    onScan(text.trim());
    onClose();
  };

  const startLiveStream = async (cameraIdOrConfig) => {
    setCamError('');
    setCamStatus('Initializing camera feed...');
    await stopCameraSafely();

    try {
      const html5Qr = new Html5Qrcode(regionId, { formatsToSupport: SUPPORTED_FORMATS, verbose: false });
      scannerRef.current = html5Qr;
      await html5Qr.start(
        cameraIdOrConfig,
        { fps: 12, qrbox: { width: 240, height: 240 } },
        (decodedText) => handleDecoded(decodedText),
        () => {}
      );
      setCamStatus('Point camera at QR code or barcode...');
    } catch (err) {
      const rawMsg = err?.message || String(err || 'Camera unavailable');
      setCamStatus('');
      if (window.isSecureContext === false) {
        setCamError(
          'Live browser camera requires HTTPS or localhost on phones. Use "Take Photo / Scan Image" below — it opens your phone camera directly without HTTPS!'
        );
      } else {
        setCamError(`Live camera blocked or unavailable (${rawMsg}). You can still use "Take Photo / Scan Image" below.`);
      }
    }
  };

  useEffect(() => {
    let mounted = true;
    Html5Qrcode.getCameras()
      .then((list) => {
        if (!mounted) return;
        setCameras(list || []);
        if (list && list.length > 0) {
          // Prefer rear camera on phones/tablets when available
          const back = list.find((c) => /back|rear|environment/i.test(c.label));
          const picked = (back || list[0]).id;
          setSelectedCamId(picked);
          startLiveStream(picked);
        } else {
          startLiveStream({ facingMode: 'environment' });
        }
      })
      .catch(() => {
        if (mounted) startLiveStream({ facingMode: 'environment' });
      });

    return () => {
      mounted = false;
      stopCameraSafely();
    };
  }, []);

  const handlePhotoCapture = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setCamError('');
    setCamStatus('Decoding image...');
    await stopCameraSafely();

    try {
      const fileScanner = new Html5Qrcode(regionId, { formatsToSupport: SUPPORTED_FORMATS, verbose: false });
      scannerRef.current = fileScanner;
      const decoded = await fileScanner.scanFile(file, true);
      await handleDecoded(decoded);
    } catch {
      playErrorBuzzer();
      setCamStatus('');
      setCamError('Could not read a QR/Barcode from that photo. Hold closer with good lighting and try again.');
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/65 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="neu-card max-w-md w-full p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-lg font-black flex items-center gap-2">
            <Camera className="w-5 h-5 text-[#3b5bdb]" /> {title}
          </h3>
          <button
            type="button"
            onClick={async () => {
              await stopCameraSafely();
              onClose();
            }}
            className="neu-btn p-2"
            aria-label="Close Scanner"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Camera Selector when multiple webcams exist */}
        {cameras.length > 1 && (
          <div className="flex gap-2">
            <select
              className="neu-input py-2 text-xs"
              value={selectedCamId}
              onChange={(e) => {
                setSelectedCamId(e.target.value);
                startLiveStream(e.target.value);
              }}
            >
              {cameras.map((c, idx) => (
                <option key={c.id} value={c.id}>
                  {c.label || `Camera ${idx + 1}`}
                </option>
              ))}
            </select>
            <button type="button" onClick={() => startLiveStream(selectedCamId)} className="neu-btn px-3 py-2 text-xs">
              <RefreshCw className="w-4 h-4" />
            </button>
          </div>
        )}

        {/* Live Video Mount */}
        <div className="neu-inset p-2 overflow-hidden bg-slate-950/90 min-h-[240px] flex items-center justify-center">
          <div id={regionId} className="w-full" />
        </div>

        {camStatus && <div className="text-xs font-bold text-center text-[#3b5bdb]">{camStatus}</div>}

        {camError && (
          <div className="p-3 rounded-xl bg-amber-100 border border-amber-300 text-amber-950 text-xs font-semibold">
            {camError}
          </div>
        )}

        {/* Native Phone Camera Snapshot / Image Scan Fallback (Works over HTTP Wi-Fi too!) */}
        <div className="pt-1 border-t border-slate-300/60 space-y-2">
          <label className="neu-btn neu-btn-primary w-full cursor-pointer py-3 text-sm">
            <ImagePlus className="w-5 h-5" />
            <span>Take Photo / Scan QR Image</span>
            <input
              type="file"
              accept="image/*"
              capture="environment"
              onChange={handlePhotoCapture}
              className="hidden"
            />
          </label>
          <p className="text-[11px] text-center text-[#516078]">
            Use Live Webcam on laptop (<code>localhost</code>) or Snap Photo from your mobile phone camera!
          </p>
        </div>
      </div>
    </div>
  );
}
