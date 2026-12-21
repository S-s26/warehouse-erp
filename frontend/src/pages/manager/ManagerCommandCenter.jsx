/**
 * frontend/src/pages/manager/ManagerCommandCenter.jsx
 * Portal 2A: Business Admin & Warehouse Manager Operational Dashboard.
 */
import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  Boxes,
  ClipboardCheck,
  PackageCheck,
  RefreshCw,
  ShieldAlert,
  TrendingUp,
  Users,
  Warehouse,
} from 'lucide-react';
import api, { extractApiError } from '../../api/client';
import { useAuth } from '../../context/AuthContext';

export default function ManagerCommandCenter() {
  const { user } = useAuth();
  const [stats, setStats] = useState({
    warehouses: 0,
    products: 0,
    available: 0,
    held: 0,
    unpicked: 0,
    verifyPending: 0,
    strikeLocked: 0,
    exceptions: 0,
    lowStock: [],
  });
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);

  const loadOverview = async () => {
    try {
      const [whRes, prodRes, ledRes, verRes, shipRes] = await Promise.all([
        user?.role === 'SUPERVISOR' ? Promise.resolve({ data: [] }) : api.get('/api/inventory/warehouses/').catch(() => ({ data: [] })),
        user?.role === 'SUPERVISOR' ? Promise.resolve({ data: [] }) : api.get('/api/inventory/products/').catch(() => ({ data: [] })),
        api.get('/api/inventory/ledger/'),
        api.get('/api/inventory/verify/queue/'),
        api.get('/api/orders/manage/shipments/'),
      ]);

      const balances = ledRes.data?.balances || [];
      const verifyList = verRes.data || [];
      const shipments = shipRes.data || [];

      setStats({
        warehouses: whRes.data?.length || (user?.staff_assignment ? 1 : 0),
        products: prodRes.data?.length || balances.length,
        available: balances.reduce((s, b) => s + (b.available_qty || 0), 0),
        held: balances.reduce((s, b) => s + (b.soft_held_qty || 0), 0),
        unpicked: balances.reduce((s, b) => s + (b.paid_unpicked_qty || 0), 0),
        verifyPending: verifyList.filter((t) => t.status === 'PENDING_VERIFICATION').length,
        strikeLocked: verifyList.filter((t) => t.status === 'STRIKE_LOCKED').length,
        exceptions: shipments.filter((s) => s.status === 'EXCEPTION_HOLD').length,
        lowStock: balances.filter((b) => b.available_qty <= 5),
      });
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  useEffect(() => {
    loadOverview();
  }, []);

  const handleRebuildRedis = async () => {
    setBusy(true);
    try {
      const res = await api.post('/api/inventory/admin/rebuild-cache/');
      setMsg(res.data?.message || 'Redis cache synced cleanly.');
    } catch (err) {
      setMsg(extractApiError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="neu-card p-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <span className="neu-badge bg-indigo-100 text-indigo-900">
            {user?.role?.replace(/_/g, ' ')} {user?.staff_assignment ? `· ${user.staff_assignment.warehouse_name}` : '· Global Tenant Scope'}
          </span>
          <h1 className="text-2xl sm:text-3xl font-extrabold mt-2">
            {user?.business_name || 'Warehouse'} Operations Command
          </h1>
        </div>
        <div className="flex flex-wrap gap-2.5">
          {user?.role === 'BUSINESS_ADMIN' && (
            <button disabled={busy} onClick={handleRebuildRedis} className="neu-btn text-xs">
              <RefreshCw className="w-4 h-4" /> Sync Redis Stock
            </button>
          )}
          <button onClick={loadOverview} className="neu-btn neu-btn-primary text-xs">
            Refresh Metrics
          </button>
        </div>
      </div>

      {msg && (
        <div className="p-3.5 rounded-2xl bg-indigo-100 text-indigo-950 font-semibold text-sm">{msg}</div>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="neu-card-sm p-4 space-y-1">
          <div className="text-xs font-bold text-[#516078] flex items-center gap-1.5">
            <TrendingUp className="w-4 h-4 text-emerald-600" /> Live Available Units
          </div>
          <div className="text-3xl font-black text-emerald-700">{stats.available}</div>
          <div className="text-[11px] text-[#516078]">{stats.warehouses} active hub(s)</div>
        </div>

        <div className="neu-card-sm p-4 space-y-1">
          <div className="text-xs font-bold text-[#516078] flex items-center gap-1.5">
            <PackageCheck className="w-4 h-4 text-indigo-600" /> Paid / Held Units
          </div>
          <div className="text-3xl font-black text-indigo-700">{stats.unpicked + stats.held}</div>
          <div className="text-[11px] text-[#516078]">{stats.unpicked} waiting pick · {stats.held} 10m hold</div>
        </div>

        <Link to="/manager/verify" className="neu-card-sm p-4 space-y-1 block hover:scale-[1.01] transition">
          <div className="text-xs font-bold text-[#516078] flex items-center gap-1.5">
            <ClipboardCheck className="w-4 h-4 text-amber-600" /> Verification Queue
          </div>
          <div className="text-3xl font-black text-amber-700">{stats.verifyPending}</div>
          <div className="text-[11px] font-bold text-rose-700">
            {stats.strikeLocked} Strike-Locked Alert(s)
          </div>
        </Link>

        <Link to="/manager/orders" className="neu-card-sm p-4 space-y-1 block hover:scale-[1.01] transition">
          <div className="text-xs font-bold text-[#516078] flex items-center gap-1.5">
            <ShieldAlert className="w-4 h-4 text-rose-600" /> Pick Exceptions
          </div>
          <div className="text-3xl font-black text-rose-700">{stats.exceptions}</div>
          <div className="text-[11px] text-[#516078]">Shipments needing repick/review</div>
        </Link>
      </div>

      {/* Quick Action Shortcuts */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Link to="/manager/catalog" className="neu-card p-5 flex items-center gap-4 hover:scale-[1.01] transition">
          <div className="w-12 h-12 rounded-2xl neu-btn-primary flex items-center justify-center shrink-0">
            <Warehouse className="w-6 h-6 text-white" />
          </div>
          <div>
            <div className="font-extrabold">Hubs, Bins, Catalog &amp; POs</div>
            <div className="text-xs text-[#516078]">Add SKUs, print QR stickers &amp; schedule PO arrivals.</div>
          </div>
        </Link>

        <Link to="/manager/verify" className="neu-card p-5 flex items-center gap-4 hover:scale-[1.01] transition">
          <div className="w-12 h-12 rounded-2xl neu-btn-warning flex items-center justify-center shrink-0">
            <ClipboardCheck className="w-6 h-6 text-white" />
          </div>
          <div>
            <div className="font-extrabold">Spot-Check &amp; Audit Ledger</div>
            <div className="text-xs text-[#516078]">Verify shelves live, unlock strikes &amp; export CSV.</div>
          </div>
        </Link>

        <Link to="/manager/orders" className="neu-card p-5 flex items-center gap-4 hover:scale-[1.01] transition">
          <div className="w-12 h-12 rounded-2xl neu-btn-success flex items-center justify-center shrink-0">
            <Users className="w-6 h-6 text-white" />
          </div>
          <div>
            <div className="font-extrabold">Orders, Delivery &amp; Staff</div>
            <div className="text-xs text-[#516078]">Assign Receiver/Picker duties &amp; mark deliveries.</div>
          </div>
        </Link>
      </div>

      {/* Low Stock Attention Table */}
      <div className="neu-card p-5 space-y-3">
        <h2 className="text-lg font-extrabold flex items-center gap-2">
          <AlertTriangle className="w-5 h-5 text-amber-600" /> Low / Out-of-Stock Alerts (&le; 5 Available)
        </h2>
        {stats.lowStock.length === 0 ? (
          <div className="text-sm text-[#516078]">All stocked SKUs are healthy!</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead>
                <tr className="text-xs uppercase text-[#516078] border-b border-slate-300/60">
                  <th className="py-2 pr-4">Warehouse</th>
                  <th className="py-2 pr-4">SKU</th>
                  <th className="py-2 pr-4">Product</th>
                  <th className="py-2 pr-4">Available</th>
                  <th className="py-2">Physical Total</th>
                </tr>
              </thead>
              <tbody>
                {stats.lowStock.map((b) => (
                  <tr key={b.id} className="border-b border-slate-300/40">
                    <td className="py-2.5 pr-4 font-bold">{b.warehouse_code}</td>
                    <td className="py-2.5 pr-4 font-mono text-xs">{b.product_sku}</td>
                    <td className="py-2.5 pr-4 font-semibold">{b.product_name}</td>
                    <td className="py-2.5 pr-4 font-black text-rose-700">{b.available_qty}</td>
                    <td className="py-2.5 font-bold">{b.physical_total_qty}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
