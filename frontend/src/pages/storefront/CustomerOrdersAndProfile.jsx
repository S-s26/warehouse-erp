/**
 * frontend/src/pages/storefront/CustomerOrdersAndProfile.jsx
 * Portal 1C: Customer Order Timeline, GST PDF Invoice Download, Cancel Order
 * (strictly hides internal warehouses!) + B2C/B2B Tax ID & Address Manager.
 */
import React, { useEffect, useState } from 'react';
import {
  Building,
  CheckCircle2,
  FileDown,
  MapPin,
  Package,
  Trash2,
  UserCheck,
  XCircle,
} from 'lucide-react';
import api, { API_BASE_URL, extractApiError } from '../../api/client';
import { useAuth } from '../../context/AuthContext';

export function MyOrdersPage() {
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState('');

  const loadOrders = async () => {
    setLoading(true);
    try {
      const res = await api.get('/api/orders/my-orders/');
      setOrders(res.data || []);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadOrders();
  }, []);

  const handlePayNowMock = async (orderNumber) => {
    try {
      await api.post('/api/orders/payments/webhook/', {
        gateway_event_id: `retry_${orderNumber}_${Date.now()}`,
        event_type: 'payment.captured',
        order_number: orderNumber,
        payment_id: `PAY-${Date.now()}`,
      });
      setMsg(`Order ${orderNumber} paid cleanly!`);
      loadOrders();
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  const handleCancelOrder = async (orderId) => {
    const reason = window.prompt('Reason for cancellation:', 'Ordered by mistake');
    if (!reason) return;
    try {
      await api.post(`/api/orders/my-orders/${orderId}/cancel/`, { reason });
      setMsg('Order cancelled and held inventory released.');
      loadOrders();
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  if (loading) return <div className="neu-card p-8 text-center font-bold">Loading Your Orders...</div>;

  return (
    <div className="space-y-5">
      <div className="neu-card p-5 flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-extrabold">My Orders &amp; Tax Invoices</h1>
          <p className="text-xs text-[#516078]">
            Track multi-package shipments and download official GST PDF invoices once packed.
          </p>
        </div>
        <button onClick={loadOrders} className="neu-btn text-xs">Refresh</button>
      </div>

      {msg && <div className="p-3.5 rounded-2xl bg-indigo-100 text-indigo-950 font-semibold text-sm">{msg}</div>}

      {orders.length === 0 ? (
        <div className="neu-card p-10 text-center text-[#516078] font-semibold">
          You have not placed any orders yet.
        </div>
      ) : (
        <div className="space-y-5">
          {orders.map((ord) => (
            <div key={ord.id} className="neu-card p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-300/60 pb-3">
                <div>
                  <div className="font-black text-lg">{ord.order_number}</div>
                  <div className="text-xs text-[#516078]">
                    Seller: <b>{ord.business_name}</b> · Pin: {ord.delivery_pincode} ·{' '}
                    {ord.checkout_reference ? `Batch: ${ord.checkout_reference} · ` : ''}
                    {new Date(ord.created_at).toLocaleString()}
                  </div>
                </div>
                <div className="flex items-center gap-2.5 flex-wrap">
                  {Number(ord.discount_total || 0) > 0 && (
                    <span className="neu-badge bg-emerald-100 text-emerald-900">
                      B2B GST Discount: -₹{Number(ord.discount_total).toLocaleString('en-IN')}
                    </span>
                  )}
                  {ord.payout?.status === 'TRANSFERRED' && (
                    <span className="neu-badge bg-teal-100 text-teal-900">
                      Seller Payout: {ord.payout.transfer_reference}
                    </span>
                  )}
                  <span className="neu-badge bg-indigo-100 text-indigo-900">{ord.status}</span>
                  <span className="font-black text-lg">₹{Number(ord.grand_total).toLocaleString('en-IN')}</span>
                </div>
              </div>

              {/* Shipments (Zero Warehouse Name/ID Leakage — uses Package #) */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {(ord.shipments || []).map((ship, idx) => (
                  <div key={ship.id} className="neu-card-sm p-4 space-y-2.5">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-extrabold flex items-center gap-1.5">
                        <Package className="w-4 h-4 text-[#3b5bdb]" />
                        Package #{idx + 1} ({ship.shipment_number})
                      </span>
                      <span className="neu-badge bg-slate-200 text-slate-900">{ship.status}</span>
                    </div>
                    <div className="space-y-1 text-xs">
                      {ship.items.map((it) => (
                        <div key={it.id} className="flex justify-between">
                          <span>{it.product_name} × {it.quantity}</span>
                          <span className="font-bold">₹{Number(it.line_total).toLocaleString('en-IN')}</span>
                        </div>
                      ))}
                    </div>
                    <div className="text-[11px] text-[#516078] flex flex-wrap justify-between gap-2 pt-1.5 border-t border-slate-300/60">
                      <span>
                        GST: {Number(ship.igst_total) > 0
                          ? `IGST ₹${ship.igst_total}`
                          : `CGST ₹${ship.cgst_total} + SGST ₹${ship.sgst_total}`}
                        {Number(ship.discount_amount || 0) > 0
                          ? ` · B2B GST Discount: -₹${ship.discount_amount} = Payable ₹${ship.total_amount}`
                          : ` · Payable ₹${ship.total_amount}`}
                      </span>
                      {ship.invoice_pdf_url && (
                        <a
                          href={`${API_BASE_URL}${ship.invoice_pdf_url}`}
                          target="_blank"
                          rel="noreferrer"
                          className="text-[#3b5bdb] font-extrabold inline-flex items-center gap-1 hover:underline"
                        >
                          <FileDown className="w-3.5 h-3.5" /> Invoice PDF
                        </a>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              <div className="flex flex-wrap gap-2.5 justify-end">
                {ord.status === 'AWAITING_PAYMENT' && (
                  <button
                    onClick={() => handlePayNowMock(ord.order_number)}
                    className="neu-btn neu-btn-success text-xs"
                  >
                    Complete Payment (Simulate Capture)
                  </button>
                )}
                {['AWAITING_PAYMENT', 'PAID'].includes(ord.status) && (
                  <button
                    onClick={() => handleCancelOrder(ord.id)}
                    className="neu-btn neu-btn-danger text-xs"
                  >
                    <XCircle className="w-4 h-4" /> Cancel Order
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function ProfileAndAddressesPage() {
  const { user, refreshProfile } = useAuth();
  const [form, setForm] = useState({
    first_name: user?.first_name || '',
    last_name: user?.last_name || '',
    phone_number: user?.customer_profile?.phone_number || '',
    account_type: user?.customer_profile?.account_type || 'PERSONAL',
    company_name: user?.customer_profile?.company_name || '',
    tax_id: user?.customer_profile?.tax_id || '',
  });
  const [addresses, setAddresses] = useState([]);
  const [addrForm, setAddrForm] = useState({
    label: 'Work',
    recipient_name: '',
    phone: '',
    street: '',
    city: '',
    state: 'Delhi',
    pincode: '',
    is_default: false,
  });
  const [msg, setMsg] = useState('');

  const loadAddresses = async () => {
    const res = await api.get('/api/users/addresses/');
    setAddresses(res.data || []);
  };

  useEffect(() => {
    loadAddresses();
  }, []);

  const saveProfile = async (e) => {
    e.preventDefault();
    try {
      await api.patch('/api/users/profile/', form);
      await refreshProfile();
      setMsg('Profile & billing GST details saved!');
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  const addAddress = async (e) => {
    e.preventDefault();
    try {
      await api.post('/api/users/addresses/', addrForm);
      setAddrForm({ label: 'Home', recipient_name: '', phone: '', street: '', city: '', state: 'Delhi', pincode: '', is_default: false });
      loadAddresses();
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  const deleteAddress = async (id) => {
    await api.delete(`/api/users/addresses/${id}/`);
    loadAddresses();
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <form onSubmit={saveProfile} className="neu-card p-6 space-y-4">
        <h2 className="text-xl font-extrabold flex items-center gap-2">
          <UserCheck className="w-5 h-5 text-[#3b5bdb]" /> Profile &amp; Optional GST Billing
        </h2>
        {msg && <div className="p-3 rounded-xl bg-emerald-100 text-emerald-900 text-xs font-bold">{msg}</div>}
        <div className="grid grid-cols-2 gap-3">
          <input className="neu-input" placeholder="First Name" value={form.first_name} onChange={(e) => setForm({ ...form, first_name: e.target.value })} />
          <input className="neu-input" placeholder="Last Name" value={form.last_name} onChange={(e) => setForm({ ...form, last_name: e.target.value })} />
        </div>
        <input className="neu-input" placeholder="Phone Number" value={form.phone_number} onChange={(e) => setForm({ ...form, phone_number: e.target.value })} />
        <select className="neu-input" value={form.account_type} onChange={(e) => setForm({ ...form, account_type: e.target.value })}>
          <option value="PERSONAL">Individual B2C Buyer (Normal Tax-Included Price)</option>
          <option value="BUSINESS">Business B2B Buyer (GSTIN Required for GST Exemption)</option>
        </select>
        {form.account_type === 'BUSINESS' && (
          <div className="neu-inset p-3.5 space-y-2.5">
            <div className="text-xs font-bold text-[#516078] flex items-center gap-1.5">
              <Building className="w-4 h-4" /> Company GST Billing Details
            </div>
            <input className="neu-input" placeholder="Company Legal Name" value={form.company_name} onChange={(e) => setForm({ ...form, company_name: e.target.value })} />
            <input className="neu-input" placeholder="GSTIN / Tax ID (Optional)" value={form.tax_id} onChange={(e) => setForm({ ...form, tax_id: e.target.value })} />
          </div>
        )}
        <button type="submit" className="neu-btn neu-btn-primary w-full">
          <CheckCircle2 className="w-4 h-4" /> Save Profile
        </button>
      </form>

      <div className="neu-card p-6 space-y-4">
        <h2 className="text-xl font-extrabold flex items-center gap-2">
          <MapPin className="w-5 h-5 text-[#3b5bdb]" /> Saved Delivery Addresses
        </h2>
        <div className="space-y-2.5">
          {addresses.map((a) => (
            <div key={a.id} className="neu-card-sm p-3.5 flex items-center justify-between gap-2 text-xs">
              <div>
                <div className="font-extrabold text-sm">{a.label} {a.is_default && <span className="text-emerald-700">(Default)</span>}</div>
                <div className="text-[#516078]">{a.recipient_name} · {a.street}, {a.city}, {a.state} - <b>{a.pincode}</b></div>
              </div>
              <button onClick={() => deleteAddress(a.id)} className="neu-btn p-2 text-rose-600"><Trash2 className="w-4 h-4" /></button>
            </div>
          ))}
        </div>

        <form onSubmit={addAddress} className="neu-inset p-4 space-y-2.5">
          <div className="text-xs font-extrabold uppercase text-[#516078]">Add New Address</div>
          <div className="grid grid-cols-2 gap-2">
            <input required className="neu-input py-2 text-xs" placeholder="Label (Home/Office)" value={addrForm.label} onChange={(e) => setAddrForm({ ...addrForm, label: e.target.value })} />
            <input required className="neu-input py-2 text-xs" placeholder="Recipient Name" value={addrForm.recipient_name} onChange={(e) => setAddrForm({ ...addrForm, recipient_name: e.target.value })} />
          </div>
          <input required className="neu-input py-2 text-xs" placeholder="Street Address" value={addrForm.street} onChange={(e) => setAddrForm({ ...addrForm, street: e.target.value })} />
          <div className="grid grid-cols-3 gap-2">
            <input required className="neu-input py-2 text-xs" placeholder="City" value={addrForm.city} onChange={(e) => setAddrForm({ ...addrForm, city: e.target.value })} />
            <input required className="neu-input py-2 text-xs" placeholder="State" value={addrForm.state} onChange={(e) => setAddrForm({ ...addrForm, state: e.target.value })} />
            <input required maxLength={6} className="neu-input py-2 text-xs" placeholder="6-digit Pin" value={addrForm.pincode} onChange={(e) => setAddrForm({ ...addrForm, pincode: e.target.value.replace(/\D/g, '') })} />
          </div>
          <input required className="neu-input py-2 text-xs" placeholder="Phone Number" value={addrForm.phone} onChange={(e) => setAddrForm({ ...addrForm, phone: e.target.value })} />
          <button type="submit" className="neu-btn neu-btn-primary w-full text-xs">Add Address</button>
        </form>
      </div>
    </div>
  );
}
