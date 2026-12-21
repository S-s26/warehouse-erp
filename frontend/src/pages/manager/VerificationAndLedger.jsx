/**
 * frontend/src/pages/manager/VerificationAndLedger.jsx
 * Portal 2C: Maker-Checker Spot Verification Queue, 3-Strike Unlock Controls,
 * Dual-Guard Stock Adjustments, and Immutable Audit Ledger + CSV Export.
 */
import React, { useEffect, useState } from 'react';
import {
  Camera,
  CheckCircle2,
  Download,
  LockOpen,
  ShieldAlert,
  SlidersHorizontal,
  XCircle,
} from 'lucide-react';
import api, { extractApiError } from '../../api/client';
import CameraScannerModal from '../../components/CameraScannerModal';
import { useAuth } from '../../context/AuthContext';

export default function VerificationAndLedger() {
  const { user } = useAuth();
  const [queue, setQueue] = useState([]);
  const [balances, setBalances] = useState([]);
  const [movements, setMovements] = useState([]);
  const [bins, setBins] = useState([]);
  const [products, setProducts] = useState([]);
  const [msg, setMsg] = useState('');

  // Spot Check State per task id
  const [verifyInputs, setVerifyInputs] = useState({});
  const [camModal, setCamModal] = useState(null); // { title, onScan }
  const [adjForm, setAdjForm] = useState({
    bin_id: '',
    product_id: '',
    movement_type: 'SHRINKAGE',
    quantity_delta: -1,
    reason_notes: '',
  });
  const [skuFilter, setSkuFilter] = useState('');

  const loadData = async () => {
    try {
      const [qRes, lRes, bRes] = await Promise.all([
        api.get('/api/inventory/verify/queue/'),
        api.get('/api/inventory/ledger/', { params: skuFilter ? { sku: skuFilter } : {} }),
        api.get('/api/inventory/bins/'),
      ]);
      setQueue(qRes.data || []);
      setBalances(lRes.data?.balances || []);
      setMovements(lRes.data?.movements || []);
      setBins(bRes.data || []);
      if (bRes.data?.length && !adjForm.bin_id) {
        setAdjForm((f) => ({ ...f, bin_id: String(bRes.data[0].id) }));
      }
      if (['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER'].includes(user?.role)) {
        const pRes = await api.get('/api/inventory/products/');
        setProducts(pRes.data || []);
        if (pRes.data?.length && !adjForm.product_id) {
          setAdjForm((f) => ({ ...f, product_id: String(pRes.data[0].id) }));
        }
      }
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleUnlock = async (taskId, decision) => {
    const notes = window.prompt(`Supervisor notes to ${decision} batch:`, 'Recount authorized') || '';
    try {
      await api.post(`/api/inventory/verify/${taskId}/unlock/`, { decision, notes });
      setMsg(`Batch #${taskId} ${decision}ED.`);
      loadData();
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  const handleSpotVerify = async (task, action) => {
    const inp = verifyInputs[task.id] || {
      bin_code: task.actual_bin_code || task.suggested_bin_code,
      barcode: task.product_barcode,
      actual_qty: task.quantity,
      shortage_reason: '',
    };
    try {
      const res = await api.post(`/api/inventory/verify/${task.id}/complete/`, {
        action,
        bin_code: inp.bin_code,
        barcode: inp.barcode,
        actual_qty: Number(inp.actual_qty),
        shortage_reason: inp.shortage_reason || (action === 'REJECT' ? 'Supervisor shelf rejection' : ''),
      });
      setMsg(
        action === 'APPROVE'
          ? `Verified LIVE! Added ${res.data.live_qty} units (Shortage: ${res.data.shortage_qty}) & synced to Redis.`
          : `Batch #${task.id} rejected cleanly.`
      );
      loadData();
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  const handleAdjustment = async (e) => {
    e.preventDefault();
    try {
      await api.post('/api/inventory/adjustments/', {
        ...adjForm,
        bin_id: Number(adjForm.bin_id),
        product_id: Number(adjForm.product_id),
        quantity_delta: Number(adjForm.quantity_delta),
      });
      setMsg('Audit stock adjustment recorded cleanly.');
      setAdjForm((f) => ({ ...f, reason_notes: '' }));
      loadData();
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  const downloadCsv = async () => {
    const res = await api.get('/api/inventory/ledger/?export=csv', { responseType: 'blob' });
    const url = window.URL.createObjectURL(new Blob([res.data]));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', 'stock_ledger.csv');
    document.body.appendChild(link);
    link.click();
    link.remove();
  };

  return (
    <div className="space-y-6">
      {msg && <div className="p-3.5 rounded-2xl bg-indigo-100 text-indigo-950 font-semibold text-sm">{msg}</div>}

      {/* SECTION 1: MAKER-CHECKER SPOT VERIFICATION & 3-STRIKE LOCKS */}
      <div className="neu-card p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-xl font-extrabold flex items-center gap-2">
              <ShieldAlert className="w-5 h-5 text-amber-600" /> Shelf Spot-Verification &amp; Strike Locks
            </h1>
            <p className="text-xs text-[#516078]">
              Received items remain hidden from buyers until verified against shelf Bin QR + Box Barcode here.
            </p>
          </div>
          <button onClick={loadData} className="neu-btn text-xs">Refresh</button>
        </div>

        {queue.length === 0 ? (
          <div className="text-sm text-[#516078] py-4 text-center">No batches waiting for verification or unlock.</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {queue.map((t) => {
              const isLocked = t.status === 'STRIKE_LOCKED';
              const inp = verifyInputs[t.id] || {
                bin_code: t.actual_bin_code || t.suggested_bin_code,
                barcode: t.product_barcode,
                actual_qty: t.quantity,
                shortage_reason: '',
              };
              const setInp = (patch) => setVerifyInputs((prev) => ({ ...prev, [t.id]: { ...inp, ...patch } }));

              return (
                <div
                  key={t.id}
                  className={`neu-card-sm p-4 space-y-3 border-2 ${isLocked ? 'border-rose-400 bg-rose-50/40' : 'border-amber-300'}`}
                >
                  <div className="flex items-center justify-between">
                    <div className="font-extrabold">{t.product_name} ({t.product_sku})</div>
                    <span className={`neu-badge ${isLocked ? 'bg-rose-200 text-rose-950' : 'bg-amber-100 text-amber-900'}`}>
                      {t.status}
                    </span>
                  </div>
                  <div className="text-xs text-[#516078]">
                    Bin: <b>{t.actual_bin_code || t.suggested_bin_code}</b> · Worker Qty: <b>{t.quantity}</b> · Worker: {t.placed_by_username}
                  </div>

                  {isLocked ? (
                    <div className="flex gap-2 pt-2">
                      <button onClick={() => handleUnlock(t.id, 'UNLOCK')} className="neu-btn neu-btn-warning flex-1 text-xs">
                        <LockOpen className="w-4 h-4" /> Unlock for Retry
                      </button>
                      <button onClick={() => handleUnlock(t.id, 'REJECT')} className="neu-btn neu-btn-danger text-xs">
                        Reject Batch
                      </button>
                    </div>
                  ) : (
                    <div className="space-y-2 pt-1 text-xs">
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <div className="flex gap-1.5">
                          <input className="neu-input py-2 text-xs font-mono" placeholder="Scan Bin Code" value={inp.bin_code} onChange={(e) => setInp({ bin_code: e.target.value })} />
                          <button
                            type="button"
                            onClick={() => setCamModal({ title: 'Scan Shelf Bin QR', onScan: (c) => setInp({ bin_code: c.toUpperCase() }) })}
                            className="neu-btn p-2 text-xs shrink-0"
                            title="Camera Scan Bin QR"
                          >
                            <Camera className="w-4 h-4 text-[#3b5bdb]" />
                          </button>
                        </div>
                        <div className="flex gap-1.5">
                          <input className="neu-input py-2 text-xs font-mono" placeholder="Scan Item Barcode" value={inp.barcode} onChange={(e) => setInp({ barcode: e.target.value })} />
                          <button
                            type="button"
                            onClick={() => setCamModal({ title: 'Scan Random Item QR', onScan: (c) => setInp({ barcode: c }) })}
                            className="neu-btn p-2 text-xs shrink-0"
                            title="Camera Scan Item Barcode"
                          >
                            <Camera className="w-4 h-4 text-[#3b5bdb]" />
                          </button>
                        </div>
                      </div>
                      <div className="grid grid-cols-3 gap-2">
                        <input type="number" min={1} max={t.quantity} className="neu-input py-2 text-xs" placeholder="Count" value={inp.actual_qty} onChange={(e) => setInp({ actual_qty: e.target.value })} />
                        <input className="neu-input py-2 text-xs col-span-2" placeholder="Reason if count differs / rejected" value={inp.shortage_reason} onChange={(e) => setInp({ shortage_reason: e.target.value })} />
                      </div>
                      <div className="flex gap-2">
                        <button onClick={() => handleSpotVerify(t, 'APPROVE')} className="neu-btn neu-btn-success flex-1 text-xs">
                          <CheckCircle2 className="w-4 h-4" /> Verify &amp; Go Live
                        </button>
                        <button onClick={() => handleSpotVerify(t, 'REJECT')} className="neu-btn neu-btn-danger text-xs">
                          <XCircle className="w-4 h-4" /> Reject
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* SECTION 2: ADJUSTMENTS + AUDIT LEDGER */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER'].includes(user?.role) && (
          <form onSubmit={handleAdjustment} className="neu-card p-5 space-y-3 h-fit">
            <h2 className="text-lg font-extrabold flex items-center gap-2">
              <SlidersHorizontal className="w-5 h-5 text-[#3b5bdb]" /> Stock Adjustment
            </h2>
            <select required className="neu-input" value={adjForm.bin_id} onChange={(e) => setAdjForm({ ...adjForm, bin_id: e.target.value })}>
              {bins.map((b) => <option key={b.id} value={b.id}>{b.bin_code}</option>)}
            </select>
            <select required className="neu-input" value={adjForm.product_id} onChange={(e) => setAdjForm({ ...adjForm, product_id: e.target.value })}>
              {products.map((p) => <option key={p.id} value={p.id}>{p.sku} — {p.name}</option>)}
            </select>
            <div className="grid grid-cols-2 gap-2">
              <select className="neu-input" value={adjForm.movement_type} onChange={(e) => setAdjForm({ ...adjForm, movement_type: e.target.value })}>
                <option value="SHRINKAGE">SHRINKAGE (-)</option>
                <option value="ADJUSTMENT">ADJUSTMENT (+/-)</option>
              </select>
              <input required type="number" className="neu-input" value={adjForm.quantity_delta} onChange={(e) => setAdjForm({ ...adjForm, quantity_delta: e.target.value })} />
            </div>
            <input required className="neu-input" placeholder="Mandatory audit reason *" value={adjForm.reason_notes} onChange={(e) => setAdjForm({ ...adjForm, reason_notes: e.target.value })} />
            <button type="submit" className="neu-btn neu-btn-primary w-full">Commit Ledger Entry</button>
          </form>
        )}

        <div className={`${['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER'].includes(user?.role) ? 'lg:col-span-2' : 'lg:col-span-3'} neu-card p-5 space-y-4`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-extrabold">Immutable Stock Ledger &amp; Balances</h2>
            <div className="flex gap-2">
              <input className="neu-input py-1.5 px-3 text-xs w-36" placeholder="Filter SKU..." value={skuFilter} onChange={(e) => setSkuFilter(e.target.value)} />
              <button onClick={loadData} className="neu-btn py-1.5 px-3 text-xs">Filter</button>
              <button onClick={downloadCsv} className="neu-btn neu-btn-primary py-1.5 px-3 text-xs">
                <Download className="w-3.5 h-3.5" /> CSV
              </button>
            </div>
          </div>

          <div className="overflow-x-auto max-h-96 overflow-y-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="uppercase text-[#516078] border-b border-slate-300/60">
                  <th className="py-2 pr-3">Time</th>
                  <th className="py-2 pr-3">Bin</th>
                  <th className="py-2 pr-3">SKU</th>
                  <th className="py-2 pr-3">Type</th>
                  <th className="py-2 pr-3">Qty</th>
                  <th className="py-2">Reference / Notes</th>
                </tr>
              </thead>
              <tbody>
                {movements.map((m) => (
                  <tr key={m.id} className="border-b border-slate-300/40">
                    <td className="py-2 pr-3 text-[#516078]">{new Date(m.created_at).toLocaleString()}</td>
                    <td className="py-2 pr-3 font-mono font-bold">{m.bin_code}</td>
                    <td className="py-2 pr-3 font-mono">{m.product_sku}</td>
                    <td className="py-2 pr-3 font-extrabold">{m.movement_type}</td>
                    <td className={`py-2 pr-3 font-black ${m.quantity > 0 ? 'text-emerald-700' : 'text-rose-700'}`}>
                      {m.quantity > 0 ? `+${m.quantity}` : m.quantity}
                    </td>
                    <td className="py-2">{m.reference} {m.reason_notes ? `· ${m.reason_notes}` : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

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
