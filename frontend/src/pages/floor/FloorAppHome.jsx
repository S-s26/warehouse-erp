/**
 * frontend/src/pages/floor/FloorAppHome.jsx
 * Portal 3A: Ultra-Simple Low-Literacy Warehouse Floor App.
 * Duty-filtered big tactile Neumorphic Tiles + Gate Receive + Put-Away (3-Strike Lock) + Find Item.
 */
import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  Camera,
  CheckCircle2,
  ClipboardCheck,
  HardHat,
  Layers,
  Lock,
  PackagePlus,
  ScanBarcode,
  Search,
  Truck,
  XCircle,
} from 'lucide-react';
import api, { extractApiError } from '../../api/client';
import BarcodeSticker from '../../components/BarcodeSticker';
import CameraScannerModal from '../../components/CameraScannerModal';
import { useAuth } from '../../context/AuthContext';
import { playErrorBuzzer, playSuccessBeep } from '../../utils/sound';

export default function FloorAppHome() {
  const { user } = useAuth();
  const navigate = useNavigate();

  const duty = user?.staff_assignment?.worker_duty || (['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER', 'SUPERVISOR'].includes(user?.role) ? 'BOTH' : 'NONE');
  const canPick = ['PICKER', 'BOTH'].includes(duty) || ['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER', 'SUPERVISOR'].includes(user?.role);
  const canReceive = ['RECEIVER', 'BOTH'].includes(duty) || ['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER', 'SUPERVISOR'].includes(user?.role);
  const canVerify = ['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER', 'SUPERVISOR'].includes(user?.role);

  const [mode, setMode] = useState('home'); // 'home' | 'gate' | 'putaway' | 'lookup'
  const [feedback, setFeedback] = useState(null); // { kind: 'ok'|'err', title, detail }

  // Gate Receive state
  const [pos, setPos] = useState([]);
  const [selectedPoItem, setSelectedPoItem] = useState(null);
  const [gateScan, setGateScan] = useState({ barcode: '', good_qty: 1, damaged_qty: 0 });

  // Put-Away state
  const [putawayQueue, setPutawayQueue] = useState([]);
  const [bins, setBins] = useState([]);
  const [activeTask, setActiveTask] = useState(null);
  const [putScan, setPutScan] = useState({ bin_code: '', barcode: '', quantity: 1 });

  // Item Lookup state
  const [lookupCode, setLookupCode] = useState('');
  const [lookupResult, setLookupResult] = useState(null);
  const [camModal, setCamModal] = useState(null); // { title, onScan }

  const lastScanRef = useRef(0);

  const showSensory = (kind, title, detail) => {
    if (kind === 'ok') playSuccessBeep();
    else playErrorBuzzer();
    setFeedback({ kind, title, detail });
    setTimeout(() => setFeedback(null), 4500);
  };

  const loadGateData = async () => {
    try {
      const res = await api.get('/api/inventory/pos/');
      setPos((res.data || []).filter((p) => ['EXPECTED', 'PARTIALLY_RECEIVED'].includes(p.status)));
    } catch (err) {
      showSensory('err', 'Cannot Load POs', extractApiError(err));
    }
  };

  const loadPutawayData = async () => {
    try {
      const [qRes, bRes] = await Promise.all([
        api.get('/api/inventory/putaway/queue/'),
        api.get('/api/inventory/bins/'),
      ]);
      setPutawayQueue(qRes.data || []);
      setBins(bRes.data || []);
    } catch (err) {
      showSensory('err', 'Cannot Load Put-Away', extractApiError(err));
    }
  };

  useEffect(() => {
    if (mode === 'gate') loadGateData();
    if (mode === 'putaway') loadPutawayData();
  }, [mode]);

  const submitGateCheckin = async (e) => {
    e.preventDefault();
    if (!selectedPoItem) return;
    try {
      const res = await api.post('/api/inventory/gate/checkin/', {
        po_item_id: selectedPoItem.id,
        barcode: gateScan.barcode.trim(),
        good_qty: Number(gateScan.good_qty),
        damaged_qty: Number(gateScan.damaged_qty),
      });
      showSensory(
        'ok',
        'BOX RECEIVED!',
        `Take ${res.data.placed_qty} units to Shelf Bin: ${res.data.suggested_bin || 'N/A'}`
      );
      setSelectedPoItem(null);
      setGateScan({ barcode: '', good_qty: 1, damaged_qty: 0 });
      loadGateData();
    } catch (err) {
      showSensory('err', 'WRONG SCAN / ERROR!', extractApiError(err));
    }
  };

  const submitPutawayScan = async (e) => {
    e.preventDefault();
    if (!activeTask) return;
    const now = Date.now();
    if (now - lastScanRef.current < 500) return; // 500ms floor scan debounce!
    lastScanRef.current = now;

    try {
      const res = await api.post(`/api/inventory/putaway/${activeTask.id}/scan/`, {
        bin_code: putScan.bin_code.trim(),
        barcode: putScan.barcode.trim(),
        quantity: Number(putScan.quantity),
      });
      showSensory(
        'ok',
        'PLACED ON SHELF!',
        `Placed ${res.data.placed_qty} units at ${res.data.actual_bin}. Waiting Supervisor Spot-Check.`
      );
      setActiveTask(null);
      loadPutawayData();
    } catch (err) {
      const detail = extractApiError(err);
      const isLocked = err?.response?.status === 423 || err?.response?.data?.code === 'STRIKE_LOCKED';
      showSensory('err', isLocked ? 'BATCH LOCKED (3 MISMATCHES)!' : 'SCAN MISMATCH!', detail);
      loadPutawayData();
      setActiveTask((prev) =>
        isLocked && prev ? { ...prev, status: 'STRIKE_LOCKED', failed_scan_attempts: 3 } : prev
      );
    }
  };

  const runLookupValue = async (rawCode) => {
    const code = rawCode.trim();
    if (!code) return;
    try {
      const res = await api.get('/api/inventory/lookup/', { params: { barcode: code } });
      setLookupResult(res.data);
      playSuccessBeep();
    } catch (err) {
      setLookupResult(null);
      showSensory('err', 'ITEM NOT FOUND', extractApiError(err));
    }
  };

  const runLookup = async (e) => {
    e.preventDefault();
    await runLookupValue(lookupCode);
  };

  return (
    <div className="max-w-4xl mx-auto space-y-5">
      {/* Sticky High-Contrast Sensory Flash Banner */}
      {feedback && (
        <div
          className={`floor-flash p-5 rounded-3xl text-white shadow-xl flex items-center gap-4 ${
            feedback.kind === 'ok' ? 'bg-emerald-600' : 'bg-rose-600'
          }`}
        >
          {feedback.kind === 'ok' ? (
            <CheckCircle2 className="w-12 h-12 shrink-0" />
          ) : (
            <XCircle className="w-12 h-12 shrink-0" />
          )}
          <div>
            <div className="text-xl sm:text-2xl font-black">{feedback.title}</div>
            <div className="text-sm font-semibold opacity-95">{feedback.detail}</div>
          </div>
        </div>
      )}

      {/* Locked Hub Header */}
      <div className="neu-card p-4 sm:p-5 flex items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          {mode !== 'home' && (
            <button onClick={() => setMode('home')} className="neu-btn px-3 py-2">
              <ArrowLeft className="w-5 h-5" />
            </button>
          )}
          <div>
            <div className="text-xs font-extrabold uppercase text-[#3b5bdb] flex items-center gap-1.5">
              <HardHat className="w-4 h-4" />
              {user?.staff_assignment?.warehouse_name || 'Floor Mode'} ({user?.staff_assignment?.warehouse_code || 'GLOBAL'})
            </div>
            <h1 className="text-xl sm:text-2xl font-black">
              {mode === 'home' && 'Choose Floor Task'}
              {mode === 'gate' && 'Gate Truck Check-In'}
              {mode === 'putaway' && 'Put-Away to Shelf'}
              {mode === 'lookup' && 'Find Item Location'}
            </h1>
          </div>
        </div>
        <span className="neu-badge bg-indigo-100 text-indigo-900 font-black">DUTY: {duty}</span>
      </div>

      {/* HOME TILES */}
      {mode === 'home' && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
          {canPick && (
            <Link
              to="/floor/pack"
              className="neu-btn neu-btn-success min-h-[140px] flex-col p-6 text-center rounded-3xl"
            >
              <Truck className="w-12 h-12 text-white" />
              <div className="text-2xl font-black">PACK ORDERS</div>
              <div className="text-xs opacity-90 font-semibold">Pick Bins, Scan Items &amp; Ship</div>
            </Link>
          )}

          {canReceive && (
            <button
              type="button"
              onClick={() => setMode('gate')}
              className="neu-btn neu-btn-primary min-h-[140px] flex-col p-6 text-center rounded-3xl"
            >
              <PackagePlus className="w-12 h-12 text-white" />
              <div className="text-2xl font-black">GATE RECEIVE</div>
              <div className="text-xs opacity-90 font-semibold">Check In Expected Truck POs</div>
            </button>
          )}

          {canReceive && (
            <button
              type="button"
              onClick={() => setMode('putaway')}
              className="neu-btn neu-btn-warning min-h-[140px] flex-col p-6 text-center rounded-3xl"
            >
              <Layers className="w-12 h-12 text-white" />
              <div className="text-2xl font-black">PUT-AWAY TO SHELF</div>
              <div className="text-xs opacity-90 font-semibold">Scan Shelf QR &amp; Item Box</div>
            </button>
          )}

          <button
            type="button"
            onClick={() => setMode('lookup')}
            className="neu-btn min-h-[140px] flex-col p-6 text-center rounded-3xl"
          >
            <Search className="w-12 h-12 text-[#3b5bdb]" />
            <div className="text-2xl font-black text-[#162032]">FIND ITEM BIN</div>
            <div className="text-xs text-[#516078] font-semibold">Scan Barcode to Check Shelf Count</div>
          </button>

          {canVerify && (
            <button
              type="button"
              onClick={() => navigate('/manager/verify')}
              className="neu-btn min-h-[100px] sm:col-span-2 p-5 rounded-3xl"
            >
              <ClipboardCheck className="w-8 h-8 text-amber-700" />
              <span className="text-xl font-black">SUPERVISOR SPOT-VERIFY &amp; UNLOCK</span>
            </button>
          )}
        </div>
      )}

      {/* MODE 1: GATE CHECK-IN */}
      {mode === 'gate' && (
        <div className="space-y-4">
          {selectedPoItem ? (
            <form onSubmit={submitGateCheckin} className="neu-card p-6 space-y-5">
              <div className="flex items-center justify-between">
                <div>
                  <div className="text-xl font-black">{selectedPoItem.product_name}</div>
                  <div className="text-xs text-[#516078] font-mono">
                    Remaining Expected: <b>{selectedPoItem.remaining_qty}</b> · Print/Match Code Below:
                  </div>
                </div>
                <button type="button" onClick={() => setSelectedPoItem(null)} className="neu-btn text-xs">Back</button>
              </div>

              <BarcodeSticker
                code={selectedPoItem.product_barcode}
                title={selectedPoItem.product_name}
                subtitle={`SKU: ${selectedPoItem.product_sku}`}
              />

              <div>
                <label className="block text-sm font-black mb-1.5">1. Scan Box Barcode / QR</label>
                <div className="flex flex-wrap gap-2">
                  <input
                    autoFocus
                    required
                    className="neu-input text-lg font-mono py-3.5 flex-1 min-w-[180px]"
                    placeholder="Scan or enter barcode..."
                    value={gateScan.barcode}
                    onChange={(e) => setGateScan({ ...gateScan, barcode: e.target.value })}
                  />
                  <button
                    type="button"
                    onClick={() =>
                      setCamModal({
                        title: 'Scan Gate Box QR / Barcode',
                        onScan: (code) => setGateScan((prev) => ({ ...prev, barcode: code })),
                      })
                    }
                    className="neu-btn neu-btn-primary text-xs shrink-0"
                  >
                    <Camera className="w-4 h-4" /> Camera Scan
                  </button>
                  <button
                    type="button"
                    onClick={() => setGateScan({ ...gateScan, barcode: selectedPoItem.product_barcode })}
                    className="neu-btn text-xs shrink-0"
                  >
                    Fill Match
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-black text-emerald-800 mb-1.5">Good Boxes</label>
                  <div className="flex items-center gap-2">
                    <button type="button" onClick={() => setGateScan((g) => ({ ...g, good_qty: Math.max(0, Number(g.good_qty) - 1) }))} className="neu-btn w-12 text-xl">-</button>
                    <input type="number" min={0} max={selectedPoItem.remaining_qty} className="neu-input text-center text-xl font-black" value={gateScan.good_qty} onChange={(e) => setGateScan({ ...gateScan, good_qty: e.target.value })} />
                    <button type="button" onClick={() => setGateScan((g) => ({ ...g, good_qty: Math.min(selectedPoItem.remaining_qty, Number(g.good_qty) + 1) }))} className="neu-btn w-12 text-xl">+</button>
                  </div>
                </div>
                <div>
                  <label className="block text-sm font-black text-rose-800 mb-1.5">Damaged at Gate</label>
                  <div className="flex items-center gap-2">
                    <button type="button" onClick={() => setGateScan((g) => ({ ...g, damaged_qty: Math.max(0, Number(g.damaged_qty) - 1) }))} className="neu-btn w-12 text-xl">-</button>
                    <input type="number" min={0} className="neu-input text-center text-xl font-black" value={gateScan.damaged_qty} onChange={(e) => setGateScan({ ...gateScan, damaged_qty: e.target.value })} />
                    <button type="button" onClick={() => setGateScan((g) => ({ ...g, damaged_qty: Number(g.damaged_qty) + 1 }))} className="neu-btn w-12 text-xl">+</button>
                  </div>
                </div>
              </div>

              <button type="submit" className="neu-btn neu-btn-success w-full py-4 text-xl">
                CONFIRM TRUCK CHECK-IN
              </button>
            </form>
          ) : (
            <div className="space-y-4">
              {pos.length === 0 && (
                <div className="neu-card p-8 text-center font-bold text-[#516078]">No open trucks/POs scheduled right now.</div>
              )}
              {pos.map((po) => (
                <div key={po.id} className="neu-card p-5 space-y-3">
                  <div className="flex justify-between items-center">
                    <div className="font-black text-lg">{po.po_number} · {po.supplier_name}</div>
                    <span className="neu-badge bg-indigo-100 text-indigo-900">{po.status}</span>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {po.items.filter((i) => i.remaining_qty > 0).map((it) => (
                      <button
                        key={it.id}
                        type="button"
                        onClick={() => {
                          setSelectedPoItem(it);
                          setGateScan({ barcode: '', good_qty: Math.min(it.remaining_qty, 5), damaged_qty: 0 });
                        }}
                        className="neu-btn p-4 justify-between text-left h-auto"
                      >
                        <div>
                          <div className="font-extrabold text-base">{it.product_name}</div>
                          <div className="text-xs text-[#516078]">Expecting {it.remaining_qty} units</div>
                        </div>
                        <span className="neu-btn-primary px-3 py-1.5 rounded-xl text-xs">Receive →</span>
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* MODE 2: SHELF PUT-AWAY */}
      {mode === 'putaway' && (
        <div className="space-y-4">
          {activeTask ? (
            <form onSubmit={submitPutawayScan} className="neu-card p-6 space-y-5">
              <div className="flex justify-between items-center">
                <div>
                  <div className="text-xl font-black">{activeTask.product_name}</div>
                  <div className="text-sm text-[#516078]">Batch Qty Remaining: <b>{activeTask.quantity}</b></div>
                </div>
                <button type="button" onClick={() => setActiveTask(null)} className="neu-btn text-xs">Back</button>
              </div>

              {activeTask.status === 'STRIKE_LOCKED' ? (
                <div className="p-5 rounded-2xl bg-rose-600 text-white font-bold flex items-center gap-3">
                  <Lock className="w-8 h-8 shrink-0" />
                  <div>LOCKED AFTER 3 WRONG SCANS! Ask Supervisor to unlock this batch in Verify Queue.</div>
                </div>
              ) : (
                <>
                  <div className="p-4 rounded-2xl bg-amber-100 border-2 border-amber-400 text-amber-950 flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="text-xs font-extrabold uppercase">System Suggested Shelf Bin</div>
                      <div className="text-2xl font-black font-mono">{activeTask.suggested_bin_code}</div>
                    </div>
                    <span className="text-xs font-bold">Wrong Scans: {activeTask.failed_scan_attempts} / 3</span>
                  </div>

                  <div>
                    <label className="block text-sm font-black mb-1">1. Scan Shelf QR (or choose manual override)</label>
                    <div className="flex flex-wrap gap-2">
                      <input
                        autoFocus
                        required
                        className="neu-input font-mono text-lg flex-1 min-w-[160px]"
                        placeholder="Scan Shelf Code..."
                        value={putScan.bin_code}
                        onChange={(e) => setPutScan({ ...putScan, bin_code: e.target.value })}
                      />
                      <button
                        type="button"
                        onClick={() =>
                          setCamModal({
                            title: 'Scan Shelf Bin QR',
                            onScan: (code) => setPutScan((prev) => ({ ...prev, bin_code: code.toUpperCase() })),
                          })
                        }
                        className="neu-btn neu-btn-primary text-xs shrink-0"
                      >
                        <Camera className="w-4 h-4" /> Camera
                      </button>
                      <select
                        className="neu-input w-44 text-xs font-mono"
                        value={putScan.bin_code}
                        onChange={(e) => setPutScan({ ...putScan, bin_code: e.target.value })}
                      >
                        <option value="">Manual Bin Pick...</option>
                        {bins.map((b) => <option key={b.id} value={b.bin_code}>{b.bin_code}</option>)}
                      </select>
                    </div>
                  </div>

                  <div>
                    <label className="block text-sm font-black mb-1">2. Scan Box Barcode</label>
                    <div className="flex flex-wrap gap-2">
                      <input
                        required
                        className="neu-input font-mono text-lg flex-1 min-w-[160px]"
                        placeholder="Scan Box Barcode..."
                        value={putScan.barcode}
                        onChange={(e) => setPutScan({ ...putScan, barcode: e.target.value })}
                      />
                      <button
                        type="button"
                        onClick={() =>
                          setCamModal({
                            title: 'Scan Box QR / Barcode',
                            onScan: (code) => setPutScan((prev) => ({ ...prev, barcode: code })),
                          })
                        }
                        className="neu-btn neu-btn-primary text-xs shrink-0"
                      >
                        <Camera className="w-4 h-4" /> Camera
                      </button>
                      <button
                        type="button"
                        onClick={() => setPutScan({ ...putScan, barcode: activeTask.product_barcode })}
                        className="neu-btn text-xs shrink-0"
                      >
                        Fill Match
                      </button>
                    </div>
                  </div>

                  <div>
                    <label className="block text-sm font-black mb-1">3. Quantity Placed on This Bin (Split supported)</label>
                    <input
                      required
                      type="number"
                      min={1}
                      max={activeTask.quantity}
                      className="neu-input text-xl font-black text-center"
                      value={putScan.quantity}
                      onChange={(e) => setPutScan({ ...putScan, quantity: e.target.value })}
                    />
                  </div>

                  <button type="submit" className="neu-btn neu-btn-warning w-full py-4 text-xl">
                    CONFIRM PUT ON SHELF
                  </button>
                </>
              )}
            </form>
          ) : (
            <div className="space-y-3">
              {putawayQueue.length === 0 && (
                <div className="neu-card p-8 text-center font-bold text-[#516078]">No items waiting for shelf put-away!</div>
              )}
              {putawayQueue.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => {
                    setActiveTask(t);
                    setPutScan({ bin_code: t.suggested_bin_code, barcode: '', quantity: t.quantity });
                  }}
                  className={`neu-card w-full p-5 flex items-center justify-between text-left ${t.status === 'STRIKE_LOCKED' ? 'border-2 border-rose-500' : ''}`}
                >
                  <div>
                    <div className="font-black text-lg">{t.product_name} ({t.quantity} pcs)</div>
                    <div className="text-sm text-[#516078]">
                      Go to Bin: <b className="font-mono text-indigo-800">{t.suggested_bin_code}</b>
                    </div>
                  </div>
                  <span className={`neu-badge ${t.status === 'STRIKE_LOCKED' ? 'bg-rose-200 text-rose-950' : 'bg-amber-100 text-amber-900'}`}>
                    {t.status}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {/* MODE 3: QUICK ITEM LOOKUP */}
      {mode === 'lookup' && (
        <div className="neu-card p-6 space-y-5">
          <form onSubmit={runLookup} className="flex flex-wrap gap-2">
            <input
              autoFocus
              required
              className="neu-input text-lg font-mono flex-1 min-w-[200px]"
              placeholder="Scan Barcode or Enter SKU (e.g. TZ-MOUSE-01)"
              value={lookupCode}
              onChange={(e) => setLookupCode(e.target.value)}
            />
            <button
              type="button"
              onClick={() =>
                setCamModal({
                  title: 'Scan Item to Locate Shelf Bin',
                  onScan: (code) => {
                    setLookupCode(code);
                    runLookupValue(code);
                  },
                })
              }
              className="neu-btn neu-btn-warning px-4"
            >
              <Camera className="w-5 h-5" /> Camera
            </button>
            <button type="submit" className="neu-btn neu-btn-primary px-6">
              <ScanBarcode className="w-5 h-5" /> Find
            </button>
          </form>

          {lookupResult && (
            <div className="space-y-3">
              <div className="font-black text-xl">{lookupResult.product.name} ({lookupResult.product.sku})</div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {lookupResult.bins.map((b, i) => (
                  <div key={i} className="neu-card-sm p-4 border-l-4 border-indigo-600">
                    <div className="text-2xl font-black font-mono text-indigo-900">{b.bin_code}</div>
                    <div className="text-sm font-bold">On Shelf: {b.physical_qty} pcs (Reserved: {b.reserved_pick_qty})</div>
                  </div>
                ))}
                {lookupResult.bins.length === 0 && (
                  <div className="text-sm font-bold text-rose-700">Zero physical units in warehouse bins.</div>
                )}
              </div>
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
