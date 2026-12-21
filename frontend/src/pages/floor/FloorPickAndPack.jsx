/**
 * frontend/src/pages/floor/FloorPickAndPack.jsx
 * Portal 3B: Picker Pack Queue -> Bin-to-Bin Guided Scan with 500ms Debounce ->
 * Green Beep / Red Buzzer Feedback -> Problem Escalation -> 409 Mid-Pick Cancel Put-Back -> Dispatch Ship.
 */
import React, { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  Camera,
  CheckCircle2,
  MapPin,
  PackageCheck,
  RotateCcw,
  Send,
  XCircle,
} from 'lucide-react';
import api, { extractApiError } from '../../api/client';
import CameraScannerModal from '../../components/CameraScannerModal';
import { playErrorBuzzer, playSuccessBeep } from '../../utils/sound';

export default function FloorPickAndPack() {
  const [queueData, setQueueData] = useState({ pending_queue: [], my_active_picking: [], pending_putbacks: [] });
  const [activeShipment, setActiveShipment] = useState(null);
  const [scanInput, setScanInput] = useState('');
  const [feedback, setFeedback] = useState(null);
  const [packedDone, setPackedDone] = useState(null); // shipment packed & ready for courier ship
  const [putbackForm, setPutbackForm] = useState({}); // pbId -> target bin override
  const [camModal, setCamModal] = useState(null); // { title, onScan }

  const lastScanTime = useRef(0);
  const scanBoxRef = useRef(null);

  const flashFeedback = (kind, title, detail) => {
    if (kind === 'ok') playSuccessBeep();
    else playErrorBuzzer();
    setFeedback({ kind, title, detail });
    setTimeout(() => setFeedback(null), 4500);
  };

  const loadQueue = async () => {
    try {
      const res = await api.get('/api/orders/floor/queue/');
      const data = res.data || { pending_queue: [], my_active_picking: [], pending_putbacks: [] };
      setQueueData(data);
      if (data.my_active_picking?.length > 0) {
        setActiveShipment(data.my_active_picking[0]);
      } else {
        setActiveShipment(null);
      }
    } catch (err) {
      flashFeedback('err', 'Queue Error', extractApiError(err));
    }
  };

  useEffect(() => {
    loadQueue();
  }, []);

  const claimShipment = async (shipmentId) => {
    try {
      const res = await api.post(`/api/orders/floor/shipments/${shipmentId}/claim/`);
      setActiveShipment(res.data);
      setPackedDone(null);
      playSuccessBeep();
      setTimeout(() => scanBoxRef.current?.focus(), 100);
      loadQueue();
    } catch (err) {
      flashFeedback('err', 'Claim Failed', extractApiError(err));
    }
  };

  const processBarcodeValue = async (rawCode) => {
    const code = rawCode.trim();
    if (!activeShipment || !code) return;
    const now = Date.now();
    if (now - lastScanTime.current < 500) return; // 500ms scan gun debounce
    lastScanTime.current = now;

    try {
      const res = await api.post(`/api/orders/floor/shipments/${activeShipment.id}/scan/`, {
        barcode: code,
      });
      setScanInput('');
      if (res.data.status === 'PACKED_COMPLETE') {
        playSuccessBeep();
        setPackedDone({ ...activeShipment, invoice_number: res.data.invoice_number });
        setActiveShipment(null);
        flashFeedback('ok', 'ORDER PACKED!', `GST Invoice ${res.data.invoice_number} ready. Tap Ship to dispatch!`);
        loadQueue();
      } else {
        flashFeedback(
          'ok',
          'GOOD SCAN!',
          `${res.data.product} (${res.data.task_scanned}/${res.data.task_required})`
        );
        loadQueue();
      }
    } catch (err) {
      setScanInput('');
      if (err?.response?.data?.code === 'ORDER_CANCELLED') {
        flashFeedback('err', 'STOP! ORDER CANCELLED!', err.response.data.detail);
        setActiveShipment(null);
        loadQueue();
      } else {
        flashFeedback('err', 'WRONG ITEM SCANNED!', extractApiError(err));
      }
    }
  };

  const submitBarcodeScan = async (e) => {
    e.preventDefault();
    await processBarcodeValue(scanInput);
  };

  const reportProblem = async (reasonCode) => {
    if (!activeShipment) return;
    const notes = window.prompt(`Optional note for ${reasonCode}:`, 'Stock missing/damaged at bin') || '';
    try {
      await api.post(`/api/orders/floor/shipments/${activeShipment.id}/problem/`, {
        reason_code: reasonCode,
        notes,
      });
      flashFeedback('err', 'ESCALATED TO MANAGER', `Shipment moved to EXCEPTION_HOLD cleanly.`);
      setActiveShipment(null);
      loadQueue();
    } catch (err) {
      flashFeedback('err', 'Error Reporting Problem', extractApiError(err));
    }
  };

  const confirmPutBack = async (pb, condition) => {
    try {
      await api.post(`/api/orders/floor/putback/${pb.id}/confirm/`, {
        bin_code: putbackForm[pb.id] ?? pb.source_bin_code ?? '',
        condition,
      });
      flashFeedback('ok', 'PUT-BACK CONFIRMED', `Shelf inventory updated (${condition}).`);
      loadQueue();
    } catch (err) {
      flashFeedback('err', 'Put-Back Error', extractApiError(err));
    }
  };

  const dispatchShip = async (shipmentId) => {
    try {
      await api.post(`/api/orders/floor/shipments/${shipmentId}/ship/`);
      flashFeedback('ok', 'HANDED TO COURIER!', 'Shipment status updated to SHIPPED.');
      setPackedDone(null);
      loadQueue();
    } catch (err) {
      flashFeedback('err', 'Dispatch Error', extractApiError(err));
    }
  };

  return (
    <div className="max-w-4xl mx-auto space-y-5">
      {/* Sensory Green/Red Feedback */}
      {feedback && (
        <div
          className={`floor-flash p-5 rounded-3xl text-white shadow-xl flex items-center gap-4 ${
            feedback.kind === 'ok' ? 'bg-emerald-600' : 'bg-rose-600'
          }`}
        >
          {feedback.kind === 'ok' ? <CheckCircle2 className="w-12 h-12 shrink-0" /> : <XCircle className="w-12 h-12 shrink-0" />}
          <div>
            <div className="text-xl sm:text-2xl font-black">{feedback.title}</div>
            <div className="text-sm font-semibold">{feedback.detail}</div>
          </div>
        </div>
      )}

      {/* Top Bar */}
      <div className="neu-card p-4 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <Link to="/floor" className="neu-btn px-3 py-2">
            <ArrowLeft className="w-5 h-5" />
          </Link>
          <h1 className="text-xl sm:text-2xl font-black">Pack &amp; Dispatch Station</h1>
        </div>
        <button onClick={loadQueue} className="neu-btn text-xs">Refresh</button>
      </div>

      {/* Put-Back Alerts (Higher priority than new orders!) */}
      {queueData.pending_putbacks?.length > 0 && (
        <div className="neu-card p-5 border-2 border-rose-500 bg-rose-50/50 space-y-3">
          <div className="font-black text-lg text-rose-800 flex items-center gap-2">
            <RotateCcw className="w-6 h-6" /> CANCELLED ITEMS — RETURN TO SHELF
          </div>
          {queueData.pending_putbacks.map((pb) => (
            <div key={pb.id} className="neu-card-sm p-4 space-y-3 bg-white/80">
              <div className="font-extrabold text-base">
                {pb.product_name} × {pb.quantity} pcs → Original Bin: <span className="font-mono text-indigo-800">{pb.source_bin_code || 'Any Bin'}</span>
              </div>
              <div className="flex flex-wrap gap-2 items-center">
                <input
                  className="neu-input py-2 text-sm font-mono flex-1 min-w-[160px]"
                  placeholder="Shelf Bin Code (leave default or override)"
                  value={putbackForm[pb.id] ?? pb.source_bin_code ?? ''}
                  onChange={(e) => setPutbackForm({ ...putbackForm, [pb.id]: e.target.value })}
                />
                <button
                  type="button"
                  onClick={() =>
                    setCamModal({
                      title: 'Scan Target Shelf QR',
                      onScan: (code) => setPutbackForm((prev) => ({ ...prev, [pb.id]: code.toUpperCase() })),
                    })
                  }
                  className="neu-btn neu-btn-primary text-xs"
                >
                  <Camera className="w-4 h-4" /> Camera
                </button>
                <button onClick={() => confirmPutBack(pb, 'GOOD')} className="neu-btn neu-btn-success text-sm">
                  Returned Good to Shelf
                </button>
                <button onClick={() => confirmPutBack(pb, 'DAMAGED')} className="neu-btn neu-btn-danger text-sm">
                  Mark Damaged
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Courier Handover Card Immediately After Pack */}
      {packedDone && (
        <div className="neu-card p-6 border-2 border-emerald-500 text-center space-y-4">
          <PackageCheck className="w-14 h-14 mx-auto text-emerald-700" />
          <h2 className="text-2xl font-black">Box Packed: {packedDone.shipment_number}</h2>
          <p className="text-sm font-semibold text-[#516078]">Invoice: {packedDone.invoice_number} attached!</p>
          <button onClick={() => dispatchShip(packedDone.id)} className="neu-btn neu-btn-primary w-full py-4 text-xl">
            <Send className="w-6 h-6" /> HANDOVER TO COURIER (SHIP)
          </button>
        </div>
      )}

      {/* Active Claimed Picking Screen */}
      {activeShipment ? (
        <div className="neu-card p-5 sm:p-6 space-y-5">
          <div className="flex flex-wrap justify-between items-center gap-2">
            <div>
              <span className="neu-badge bg-indigo-100 text-indigo-900">ACTIVE PICK</span>
              <h2 className="text-2xl font-black mt-1">{activeShipment.shipment_number}</h2>
            </div>
            <div className="flex gap-2">
              <button onClick={() => reportProblem('EMPTY_BIN')} className="neu-btn neu-btn-warning text-xs">
                <AlertTriangle className="w-4 h-4" /> Empty Bin
              </button>
              <button onClick={() => reportProblem('BROKEN_ITEM')} className="neu-btn neu-btn-danger text-xs">
                <AlertTriangle className="w-4 h-4" /> Broken Item
              </button>
            </div>
          </div>

          {/* Walking-Order Bin Tasks */}
          <div className="space-y-3">
            {(activeShipment.pick_tasks || []).map((t) => {
              const done = t.scanned_qty >= t.required_qty;
              return (
                <div
                  key={t.id}
                  className={`neu-card-sm p-4 flex flex-wrap items-center justify-between gap-3 border-l-8 ${
                    done ? 'border-emerald-500 bg-emerald-50/50' : 'border-indigo-600'
                  }`}
                >
                  <div>
                    <div className="text-xs font-extrabold uppercase text-indigo-700 flex items-center gap-1">
                      <MapPin className="w-4 h-4" /> WALK TO BIN:
                    </div>
                    <div className="text-2xl font-black font-mono">{t.bin_code}</div>
                    <div className="font-bold text-base mt-0.5">{t.product_name}</div>
                    <div className="text-xs font-mono text-[#516078]">Barcode: {t.product_barcode}</div>
                  </div>
                  <div className="flex items-center gap-3">
                    <div className="text-3xl font-black">{t.scanned_qty} / {t.required_qty}</div>
                    {!done && (
                      <button
                        type="button"
                        onClick={() => setScanInput(t.product_barcode)}
                        className="neu-btn text-xs"
                      >
                        Fill Code
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          {/* High-Contrast Auto-Focus Barcode Scan Well */}
          <form onSubmit={submitBarcodeScan} className="flex flex-col sm:flex-row gap-3 pt-2">
            <input
              ref={scanBoxRef}
              autoFocus
              className="neu-input text-xl font-mono py-4 flex-1"
              placeholder="SCAN ITEM BARCODE NOW..."
              value={scanInput}
              onChange={(e) => setScanInput(e.target.value)}
            />
            <button
              type="button"
              onClick={() =>
                setCamModal({
                  title: 'Scan Item QR / Barcode to Pack',
                  onScan: (code) => processBarcodeValue(code),
                })
              }
              className="neu-btn neu-btn-primary py-4 px-6 text-base"
            >
              <Camera className="w-5 h-5" /> CAMERA SCAN
            </button>
            <button type="submit" className="neu-btn neu-btn-success py-4 px-8 text-lg">
              VERIFY &amp; PACK
            </button>
          </form>
        </div>
      ) : (
        /* Paid Queue Waiting to Claim */
        <div className="space-y-4">
          <h2 className="text-lg font-extrabold px-1">Ready Orders Waiting for Packing ({queueData.pending_queue?.length || 0})</h2>
          {(!queueData.pending_queue || queueData.pending_queue.length === 0) ? (
            <div className="neu-card p-10 text-center font-bold text-[#516078]">
              Queue is clear! Waiting for new paid customer orders.
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {queueData.pending_queue.map((ship) => (
                <div key={ship.id} className="neu-card p-5 space-y-4">
                  <div>
                    <div className="font-black text-xl">{ship.shipment_number}</div>
                    <div className="text-xs text-[#516078]">
                      Order {ship.order_number} · {ship.items?.length} SKU line(s)
                    </div>
                  </div>
                  <button
                    onClick={() => claimShipment(ship.id)}
                    className="neu-btn neu-btn-success w-full py-4 text-lg"
                  >
                    START PACKING →
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {camModal && (
        <CameraScannerModal
          title={camModal.title}
          onScan={camModal.onScan}
          onClose={() => setCamModal(null)}
        />
      )}
    </div>
  );
}
