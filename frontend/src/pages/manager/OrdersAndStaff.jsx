/**
 * frontend/src/pages/manager/OrdersAndStaff.jsx
 * Portal 2D: Manager Order Operations (Deliver / Exception Repick / Manager Cancel)
 * & Staff RBAC / Floor Duty Onboarding & Instant Token Revocation.
 */
import React, { useEffect, useState } from 'react';
import { CheckCircle2, PackageCheck, RefreshCw, ShieldCheck, ShieldOff, UserPlus, XCircle } from 'lucide-react';
import api, { extractApiError } from '../../api/client';
import { useAuth } from '../../context/AuthContext';

export default function OrdersAndStaff() {
  const { user } = useAuth();
  const isManagerOrAdmin = ['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER'].includes(user?.role);

  const [shipments, setShipments] = useState([]);
  const [payouts, setPayouts] = useState([]);
  const [staff, setStaff] = useState([]);
  const [warehouses, setWarehouses] = useState([]);
  const [statusFilter, setStatusFilter] = useState('');
  const [msg, setMsg] = useState('');

  const [staffForm, setStaffForm] = useState({
    username: '',
    email: '',
    first_name: '',
    password: '',
    role: 'WORKER',
    warehouse_id: '',
    worker_duty: 'PICKER',
  });

  const loadAll = async () => {
    try {
      const shipRes = await api.get('/api/orders/manage/shipments/', {
        params: statusFilter ? { status: statusFilter } : {},
      });
      setShipments(shipRes.data || []);

      if (isManagerOrAdmin) {
        const [stRes, whRes, payRes] = await Promise.all([
          api.get('/api/users/staff/'),
          api.get('/api/inventory/warehouses/'),
          api.get('/api/orders/manage/payouts/'),
        ]);
        setStaff(stRes.data || []);
        setWarehouses(whRes.data || []);
        setPayouts(payRes.data || []);
        if (whRes.data?.length && !staffForm.warehouse_id) {
          const defWh = user?.staff_assignment?.warehouse_id || whRes.data[0].id;
          setStaffForm((f) => ({ ...f, warehouse_id: String(defWh) }));
        }
      }
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  useEffect(() => {
    loadAll();
  }, [statusFilter]);

  const shipmentAction = async (path, label) => {
    try {
      await api.post(path);
      setMsg(label);
      loadAll();
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  const handleManagerCancel = async (orderId) => {
    const reason = window.prompt('Manager cancellation reason (required):', 'Customer requested halt before dispatch');
    if (!reason) return;
    const stockAction = window.confirm('Restore stock back to shelf? Click OK for RESTORE, Cancel for SHRINKAGE.') ? 'RESTORE' : 'SHRINKAGE';
    try {
      await api.post(`/api/orders/manage/orders/${orderId}/cancel/`, { reason, stock_action: stockAction });
      setMsg(`Order cancelled (${stockAction}). Floor picker alerted cleanly.`);
      loadAll();
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  const handleCreateStaff = async (e) => {
    e.preventDefault();
    try {
      await api.post('/api/users/staff/', {
        ...staffForm,
        warehouse_id: Number(staffForm.warehouse_id),
      });
      setStaffForm((f) => ({ ...f, username: '', email: '', first_name: '', password: '' }));
      setMsg('Staff member provisioned!');
      loadAll();
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  const updateStaffDutyOrActive = async (staffId, patch) => {
    try {
      await api.patch(`/api/users/staff/${staffId}/`, patch);
      if ('is_active' in patch) {
        setMsg(
          patch.is_active
            ? 'Staff user Activated cleanly and allowed to log in.'
            : 'Staff user Deactivated and active JWT sessions revoked immediately.'
        );
      } else {
        setMsg('Updated staff duty cleanly.');
      }
      loadAll();
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  return (
    <div className="space-y-6">
      {msg && <div className="p-3.5 rounded-2xl bg-indigo-100 text-indigo-950 font-semibold text-sm">{msg}</div>}

      {/* SECTION 1: LIVE WAREHOUSE SHIPMENTS */}
      <div className="neu-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-xl font-extrabold flex items-center gap-2">
            <PackageCheck className="w-5 h-5 text-[#3b5bdb]" /> Fulfillment Shipment Monitor
          </h1>
          <div className="flex gap-2">
            <select className="neu-input py-1.5 text-xs w-44" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">All Shipments</option>
              <option value="PAID">PAID</option>
              <option value="PICKING">PICKING</option>
              <option value="EXCEPTION_HOLD">EXCEPTION_HOLD</option>
              <option value="PACKED">PACKED</option>
              <option value="SHIPPED">SHIPPED</option>
              <option value="DELIVERED">DELIVERED</option>
            </select>
            <button onClick={loadAll} className="neu-btn py-1.5 px-3 text-xs">Refresh</button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {shipments.map((s) => (
            <div key={s.id} className="neu-card-sm p-4 space-y-2.5 text-xs">
              <div className="flex items-center justify-between">
                <div>
                  <span className="font-black text-sm">{s.shipment_number}</span>
                  <div className="text-[#516078]">
                    Order {s.order_number} · Hub <b>{s.warehouse_code}</b> · Pin {s.delivery_pincode}
                  </div>
                </div>
                <span className="neu-badge bg-indigo-100 text-indigo-900">{s.status}</span>
              </div>

              {s.exception_reason && (
                <div className="p-2 rounded-xl bg-rose-100 text-rose-900 font-bold">{s.exception_reason}</div>
              )}

              <div className="neu-inset p-2.5 space-y-1">
                {(s.items || []).map((it) => (
                  <div key={it.id} className="flex justify-between">
                    <span>{it.product_name} ({it.sku})</span>
                    <b>× {it.quantity}</b>
                  </div>
                ))}
              </div>

              <div className="flex flex-wrap gap-2 justify-end pt-1">
                {s.status === 'EXCEPTION_HOLD' && (
                  <button
                    onClick={() => shipmentAction(`/api/orders/manage/shipments/${s.id}/repick/`, `Shipment ${s.shipment_number} returned to PAID queue.`)}
                    className="neu-btn neu-btn-warning py-1.5 px-3 text-xs"
                  >
                    <RefreshCw className="w-3.5 h-3.5" /> Re-queue for Pick
                  </button>
                )}
                {s.status === 'SHIPPED' && (
                  <button
                    onClick={() => shipmentAction(`/api/orders/manage/shipments/${s.id}/deliver/`, `Shipment ${s.shipment_number} marked DELIVERED.`)}
                    className="neu-btn neu-btn-success py-1.5 px-3 text-xs"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" /> Mark Delivered
                  </button>
                )}
                {isManagerOrAdmin && ['AWAITING_PAYMENT', 'PAID', 'PICKING', 'EXCEPTION_HOLD', 'PACKED'].includes(s.status) && (
                  <button
                    onClick={() => handleManagerCancel(s.order)}
                    className="neu-btn neu-btn-danger py-1.5 px-3 text-xs"
                  >
                    <XCircle className="w-3.5 h-3.5" /> Force Cancel Order
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* SECTION 2: STAFF & DUTY ASSIGNMENT */}
      {isManagerOrAdmin && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <form onSubmit={handleCreateStaff} className="neu-card p-5 space-y-3 h-fit">
            <h2 className="text-lg font-extrabold flex items-center gap-2">
              <UserPlus className="w-5 h-5 text-[#3b5bdb]" /> Hire &amp; Assign Duty
            </h2>
            <input required className="neu-input" placeholder="Username *" value={staffForm.username} onChange={(e) => setStaffForm({ ...staffForm, username: e.target.value })} />
            <input required type="email" className="neu-input" placeholder="Email *" value={staffForm.email} onChange={(e) => setStaffForm({ ...staffForm, email: e.target.value })} />
            <input className="neu-input" placeholder="Display Name" value={staffForm.first_name} onChange={(e) => setStaffForm({ ...staffForm, first_name: e.target.value })} />
            <input required minLength={8} type="password" className="neu-input" placeholder="Password (8+ chars) *" value={staffForm.password} onChange={(e) => setStaffForm({ ...staffForm, password: e.target.value })} />
            <select className="neu-input" value={staffForm.role} onChange={(e) => setStaffForm({ ...staffForm, role: e.target.value })}>
              <option value="WORKER">Floor Worker</option>
              <option value="SUPERVISOR">Shift Supervisor</option>
              {user?.role === 'BUSINESS_ADMIN' && <option value="WAREHOUSE_MANAGER">Warehouse Manager</option>}
            </select>
            <select required className="neu-input" value={staffForm.warehouse_id} onChange={(e) => setStaffForm({ ...staffForm, warehouse_id: e.target.value })}>
              {warehouses.map((w) => <option key={w.id} value={w.id}>{w.code} — {w.name}</option>)}
            </select>
            <select className="neu-input" value={staffForm.worker_duty} onChange={(e) => setStaffForm({ ...staffForm, worker_duty: e.target.value })}>
              <option value="PICKER">Picker (Pack &amp; Ship)</option>
              <option value="RECEIVER">Receiver (Gate &amp; Put-Away)</option>
              <option value="BOTH">All Floor Duties (BOTH)</option>
              <option value="NONE">Managerial Only (NONE)</option>
            </select>
            <button type="submit" className="neu-btn neu-btn-primary w-full">Provision Staff Account</button>
          </form>

          <div className="lg:col-span-2 neu-card p-5 space-y-3">
            <h2 className="text-lg font-extrabold">Active Warehouse Staff &amp; Duties</h2>
            <div className="space-y-2.5">
              {staff.map((st) => {
                const isActive = st.is_active !== false;
                const isSelf = st.id === user?.id;
                return (
                  <div
                    key={st.id}
                    className={`neu-card-sm p-3.5 flex flex-wrap items-center justify-between gap-3 text-xs ${
                      !isActive ? 'opacity-80 bg-rose-50/40 border border-rose-200' : ''
                    }`}
                  >
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-extrabold text-sm">{st.first_name || st.username} (@{st.username})</span>
                        <span
                          className={`neu-badge text-[10px] ${
                            isActive ? 'bg-emerald-100 text-emerald-900' : 'bg-rose-100 text-rose-900'
                          }`}
                        >
                          {isActive ? 'Active' : 'Deactivated'}
                        </span>
                      </div>
                      <div className="text-[#516078] mt-0.5">
                        {st.role} · Hub: <b>{st.staff_assignment?.warehouse_code || 'GLOBAL'}</b> · Duty: <b>{st.staff_assignment?.worker_duty || 'NONE'}</b>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {st.role === 'WORKER' && (
                        <select
                          className="neu-input py-1 px-2 text-xs w-28"
                          value={st.staff_assignment?.worker_duty || 'NONE'}
                          onChange={(e) => updateStaffDutyOrActive(st.id, { worker_duty: e.target.value })}
                        >
                          <option value="RECEIVER">RECEIVER</option>
                          <option value="PICKER">PICKER</option>
                          <option value="BOTH">BOTH</option>
                          <option value="NONE">NONE</option>
                        </select>
                      )}
                      {!isSelf && (
                        isActive ? (
                          <button
                            onClick={() => updateStaffDutyOrActive(st.id, { is_active: false })}
                            className="neu-btn neu-btn-danger py-1 px-3 text-xs"
                            title="Deactivate user and immediately revoke active JWT tokens"
                          >
                            <ShieldOff className="w-3.5 h-3.5" /> Deactivate
                          </button>
                        ) : (
                          <button
                            onClick={() => updateStaffDutyOrActive(st.id, { is_active: true })}
                            className="neu-btn neu-btn-success py-1 px-3 text-xs"
                            title="Activate user so they can log in and work again"
                          >
                            <ShieldCheck className="w-3.5 h-3.5" /> Activate
                          </button>
                        )
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {/* SECTION 3: SELLER PAYOUT SPLITS CREDITED TO THIS BUSINESS */}
      {isManagerOrAdmin && (
        <div className="neu-card p-5 space-y-3">
          <h2 className="text-lg font-extrabold">Seller Payout Transfers (Direct Split Settlements)</h2>
          {payouts.length === 0 ? (
            <div className="text-xs text-[#516078]">No seller payout records yet.</div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
              {payouts.map((p) => (
                <div key={p.id} className="neu-card-sm p-3.5 space-y-1">
                  <div className="flex justify-between items-center">
                    <span className="font-black text-sm">{p.order_number}</span>
                    <span
                      className={`neu-badge text-[10px] ${
                        p.status === 'TRANSFERRED'
                          ? 'bg-emerald-100 text-emerald-900'
                          : p.status === 'REVERSED_REFUNDED'
                          ? 'bg-rose-100 text-rose-900'
                          : 'bg-amber-100 text-amber-900'
                      }`}
                    >
                      {p.status}
                    </span>
                  </div>
                  <div className="text-[#516078]">
                    Net Split: <b className="text-[#162032]">₹{Number(p.net_transfer_amount).toLocaleString('en-IN')}</b>
                  </div>
                  {p.transfer_reference && (
                    <div className="font-mono text-[11px] text-emerald-800">Ref: {p.transfer_reference}</div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
