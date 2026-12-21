/**
 * frontend/src/pages/storefront/CartAndCheckout.jsx
 * Portal 1B: Single-Business Cart + Address Selector + Two-Phase 10-Min Soft-Hold
 * Checkout + Live Gateway Simulator (Success Capture / Failed + 1-Click Retry).
 */
import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  CreditCard,
  MapPin,
  Minus,
  Plus,
  RefreshCw,
  ShieldCheck,
  ShoppingBag,
  Trash2,
} from 'lucide-react';
import api, { extractApiError } from '../../api/client';

export default function CartAndCheckout({ onCartUpdated }) {
  const navigate = useNavigate();
  const [cart, setCart] = useState(null);
  const [addresses, setAddresses] = useState([]);
  const [selectedAddrId, setSelectedAddrId] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  // Quick Inline Add Address Form
  const [showNewAddr, setShowNewAddr] = useState(false);
  const [newAddr, setNewAddr] = useState({
    label: 'Home',
    recipient_name: '',
    phone: '',
    street: '',
    city: '',
    state: 'Delhi',
    pincode: '',
    is_default: true,
  });

  // Active 10-Minute Soft Hold Order (Payment Simulation Screen)
  const [activeOrder, setActiveOrder] = useState(null);
  const [secondsLeft, setSecondsLeft] = useState(0);
  const [paymentMessage, setPaymentMessage] = useState('');

  const fetchAll = async () => {
    setLoading(true);
    try {
      const [cartRes, addrRes] = await Promise.all([
        api.get('/api/orders/cart/'),
        api.get('/api/users/addresses/'),
      ]);
      setCart(cartRes.data);
      const list = addrRes.data || [];
      setAddresses(list);
      if (list.length > 0 && !selectedAddrId) {
        const def = list.find((a) => a.is_default) || list[0];
        setSelectedAddrId(String(def.id));
      }
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchAll();
  }, []);

  useEffect(() => {
    if (!activeOrder?.expires_at || activeOrder.status !== 'AWAITING_PAYMENT') return undefined;
    const tick = () => {
      const diff = Math.max(0, Math.floor((new Date(activeOrder.expires_at).getTime() - Date.now()) / 1000));
      setSecondsLeft(diff);
    };
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, [activeOrder]);

  const updateQty = async (productId, newQty) => {
    setError('');
    try {
      if (newQty <= 0) {
        await api.delete(`/api/orders/cart/?product_id=${productId}`);
      } else {
        await api.post('/api/orders/cart/', { product_id: productId, quantity: Math.min(10, newQty) });
      }
      await fetchAll();
      if (onCartUpdated) onCartUpdated();
    } catch (err) {
      setError(extractApiError(err));
    }
  };

  const handleSaveAddress = async (e) => {
    e.preventDefault();
    setError('');
    try {
      const res = await api.post('/api/users/addresses/', newAddr);
      setShowNewAddr(false);
      await fetchAll();
      setSelectedAddrId(String(res.data.id));
    } catch (err) {
      setError(extractApiError(err));
    }
  };

  const handleInitiateCheckout = async () => {
    if (!selectedAddrId) {
      setError('Please select or add a delivery address first.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const res = await api.post('/api/orders/checkout/initiate/', {
        shipping_address_id: Number(selectedAddrId),
        billing_address_id: Number(selectedAddrId),
      });
      setActiveOrder(res.data);
      setPaymentMessage('10-Minute Soft Hold acquired across fulfillment hubs! Complete payment below.');
      if (onCartUpdated) onCartUpdated();
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const simulateWebhook = async (eventType) => {
    if (!activeOrder) return;
    setBusy(true);
    setError('');
    try {
      const res = await api.post('/api/orders/payments/webhook/', {
        gateway_event_id: `sim_${eventType}_${Date.now()}`,
        event_type: eventType,
        checkout_reference: activeOrder.checkout_reference || '',
        order_number: activeOrder.checkout_reference ? '' : activeOrder.order_number,
        payment_id: `PAY-${Math.random().toString(36).slice(2, 10).toUpperCase()}`,
      });
      if (res.data.status === 'PAID') {
        setActiveOrder({ ...activeOrder, status: 'PAID' });
        setPaymentMessage(
          `Combined payment captured! Split transfers & orders dispatched to ${activeOrder.seller_count || 1} Seller(s).`
        );
      } else if (res.data.status === 'AUTO_REFUNDED_EXPIRED') {
        setActiveOrder({ ...activeOrder, status: 'AUTO_REFUNDED_EXPIRED' });
        setPaymentMessage('Window expired and stock sold out — 100% automatic refund triggered cleanly.');
      } else {
        setPaymentMessage('Payment attempt failed — your 10-minute stock hold is STILL preserved for 1-Click Retry!');
      }
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const handleOneClickRetry = async () => {
    setBusy(true);
    setError('');
    try {
      const res = await api.post(`/api/orders/checkout/${activeOrder.id}/retry/`);
      setPaymentMessage(`Retry session ready (${res.data.payment_gateway_session_id}). Click Simulate Capture to confirm!`);
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <div className="neu-card p-8 text-center font-bold">Loading Cart...</div>;

  // Step 2: Live Soft-Hold Payment Gate
  if (activeOrder) {
    const mins = String(Math.floor(secondsLeft / 60)).padStart(2, '0');
    const secs = String(secondsLeft % 60).padStart(2, '0');
    return (
      <div className="max-w-2xl mx-auto neu-card p-6 sm:p-8 space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <span className="neu-badge bg-indigo-100 text-indigo-800">
              CHECKOUT #{activeOrder.checkout_reference || activeOrder.order_number}
            </span>
            <h2 className="text-2xl font-extrabold mt-2">
              {activeOrder.status === 'PAID' ? 'Payment Captured & Seller Payouts Triggered!' : 'Combined Multi-Seller Checkout'}
            </h2>
          </div>
          {activeOrder.status === 'AWAITING_PAYMENT' && (
            <div className="neu-inset px-4 py-2.5 text-center">
              <div className="text-[10px] font-bold uppercase text-[#516078] flex items-center gap-1 justify-center">
                <Clock className="w-3.5 h-3.5 text-amber-600" /> Hold Expires In
              </div>
              <div className="text-xl font-black font-mono text-[#3b5bdb]">{mins}:{secs}</div>
            </div>
          )}
        </div>

        <div className="p-4 rounded-2xl bg-indigo-50 border border-indigo-200 text-indigo-950 text-sm font-semibold">
          {paymentMessage}
        </div>

        {error && (
          <div className="p-3.5 rounded-2xl bg-rose-100 border border-rose-300 text-rose-900 text-sm font-semibold">
            {error}
          </div>
        )}

        <div className="neu-inset p-4 space-y-2 text-sm">
          <div className="flex justify-between">
            <span className="text-[#516078]">Status</span>
            <span className="font-extrabold">{activeOrder.status}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-[#516078]">Sellers in This Checkout</span>
            <span className="font-bold">{activeOrder.seller_count || 1} separate seller order(s) &amp; bill(s)</span>
          </div>
          {(activeOrder.orders || []).length > 0 && (
            <div className="space-y-1.5 pt-2 border-t border-slate-300/60 text-xs">
              {activeOrder.orders.map((ord) => (
                <div key={ord.id} className="flex justify-between">
                  <span>
                    <b>{ord.business_name}</b> ({ord.order_number}) · {ord.shipments?.length || 1} bill(s)
                  </span>
                  <span className="font-extrabold">Payout Split: ₹{Number(ord.grand_total).toLocaleString('en-IN')}</span>
                </div>
              ))}
            </div>
          )}
          {Number(activeOrder.discount_total || 0) > 0 && (
            <div className="flex justify-between text-emerald-700 font-bold">
              <span>B2B GST Exemption Discount (Verified GSTIN)</span>
              <span>-₹{Number(activeOrder.discount_total).toLocaleString('en-IN')}</span>
            </div>
          )}
          <div className="flex justify-between text-lg font-black pt-2 border-t border-slate-300/60">
            <span>Combined Payable ({activeOrder.is_b2b ? 'After B2B GST Discount' : 'Incl. GST'})</span>
            <span>₹{Number(activeOrder.grand_total).toLocaleString('en-IN')}</span>
          </div>
        </div>

        {activeOrder.status === 'AWAITING_PAYMENT' ? (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <button
              disabled={busy}
              onClick={() => simulateWebhook('payment.captured')}
              className="neu-btn neu-btn-success"
            >
              <CreditCard className="w-4 h-4" />
              <span>Pay &amp; Capture</span>
            </button>
            <button
              disabled={busy}
              onClick={() => simulateWebhook('payment.failed')}
              className="neu-btn neu-btn-danger"
            >
              <AlertCircle className="w-4 h-4" />
              <span>Simulate Failure</span>
            </button>
            <button
              disabled={busy}
              onClick={handleOneClickRetry}
              className="neu-btn neu-btn-primary"
            >
              <RefreshCw className="w-4 h-4" />
              <span>1-Click Retry</span>
            </button>
          </div>
        ) : (
          <div className="flex flex-wrap gap-3">
            <button onClick={() => navigate('/my-orders')} className="neu-btn neu-btn-primary flex-1">
              <CheckCircle2 className="w-4 h-4" />
              <span>Track Order &amp; Invoices</span>
            </button>
            <Link to="/" className="neu-btn">Continue Shopping</Link>
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
      {/* Left 2 Columns: Cart Items */}
      <div className="lg:col-span-2 space-y-4">
        <div className="neu-card p-5 sm:p-6">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h1 className="text-2xl font-extrabold">Your Multi-Seller Cart</h1>
              <p className="text-xs text-[#516078]">
                {cart?.items?.length
                  ? `${cart.seller_count || 1} Seller(s) in cart — one combined payment, separate seller bills & warehouse dispatch`
                  : 'Cart is empty'}
              </p>
            </div>
            {cart?.items?.length > 0 && (
              <Link to="/" className="neu-btn text-xs">+ Add More Items</Link>
            )}
          </div>

          {error && (
            <div className="mb-4 p-3 rounded-xl bg-rose-100 text-rose-900 text-sm font-semibold">{error}</div>
          )}

          {!cart?.items?.length ? (
            <div className="py-10 text-center space-y-3">
              <ShoppingBag className="w-12 h-12 mx-auto text-[#516078]" />
              <div className="font-bold">Nothing in your cart yet</div>
              <Link to="/" className="neu-btn neu-btn-primary">Browse Storefront</Link>
            </div>
          ) : (
            <div className="space-y-5">
              {(cart.seller_groups || []).map((group) => (
                <div key={group.business_id} className="neu-inset p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-300/60">
                    <span className="font-extrabold text-sm text-[#3b5bdb]">
                      Seller: {group.business_name}
                    </span>
                    <span className="text-xs font-bold text-[#516078]">
                      Seller Bill Payable: <b className="text-[#162032]">₹{Number(group.payable_total).toLocaleString('en-IN')}</b>
                    </span>
                  </div>

                  {group.items.map((item) => (
                    <div key={item.product_id} className="neu-card-sm p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                      <div>
                        <div className="font-extrabold text-base">{item.name}</div>
                        <div className="text-xs text-[#516078] font-mono">
                          SKU: {item.sku} · ₹{Number(item.unit_price_with_tax ?? item.unit_price).toLocaleString('en-IN')} (Incl. {Number(item.gst_rate)}% GST)
                        </div>
                      </div>
                      <div className="flex items-center gap-3 self-end sm:self-center">
                        <div className="neu-inset flex items-center gap-2 px-2 py-1">
                          <button
                            type="button"
                            onClick={() => updateQty(item.product_id, item.quantity - 1)}
                            className="p-1.5 hover:text-[#3b5bdb]"
                          >
                            <Minus className="w-4 h-4" />
                          </button>
                          <span className="font-extrabold w-6 text-center">{item.quantity}</span>
                          <button
                            type="button"
                            onClick={() => updateQty(item.product_id, item.quantity + 1)}
                            className="p-1.5 hover:text-[#3b5bdb]"
                          >
                            <Plus className="w-4 h-4" />
                          </button>
                        </div>
                        <div className="font-black text-right w-24">
                          ₹{Number(item.line_total_with_tax ?? item.line_subtotal).toLocaleString('en-IN')}
                        </div>
                        <button
                          type="button"
                          onClick={() => updateQty(item.product_id, 0)}
                          className="neu-btn p-2 text-rose-600"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Right Column: Delivery Address & Checkout CTA */}
      <div className="neu-card p-5 sm:p-6 space-y-5">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-extrabold flex items-center gap-2">
            <MapPin className="w-5 h-5 text-[#3b5bdb]" /> Delivery Address
          </h2>
          <button
            type="button"
            onClick={() => setShowNewAddr(!showNewAddr)}
            className="text-xs font-bold text-[#3b5bdb] underline"
          >
            {showNewAddr ? 'Cancel' : '+ New Address'}
          </button>
        </div>

        {showNewAddr && (
          <form onSubmit={handleSaveAddress} className="neu-inset p-3.5 space-y-2.5 text-sm">
            <input
              required
              className="neu-input py-2 text-sm"
              placeholder="Recipient Name"
              value={newAddr.recipient_name}
              onChange={(e) => setNewAddr({ ...newAddr, recipient_name: e.target.value })}
            />
            <input
              required
              className="neu-input py-2 text-sm"
              placeholder="Phone (10 digits)"
              value={newAddr.phone}
              onChange={(e) => setNewAddr({ ...newAddr, phone: e.target.value })}
            />
            <input
              required
              className="neu-input py-2 text-sm"
              placeholder="Street / House No"
              value={newAddr.street}
              onChange={(e) => setNewAddr({ ...newAddr, street: e.target.value })}
            />
            <div className="grid grid-cols-2 gap-2">
              <input
                required
                className="neu-input py-2 text-sm"
                placeholder="City"
                value={newAddr.city}
                onChange={(e) => setNewAddr({ ...newAddr, city: e.target.value })}
              />
              <input
                required
                className="neu-input py-2 text-sm"
                placeholder="State (e.g. Delhi)"
                value={newAddr.state}
                onChange={(e) => setNewAddr({ ...newAddr, state: e.target.value })}
              />
            </div>
            <input
              required
              maxLength={6}
              className="neu-input py-2 text-sm"
              placeholder="6-Digit Pincode (e.g. 110001)"
              value={newAddr.pincode}
              onChange={(e) => setNewAddr({ ...newAddr, pincode: e.target.value.replace(/\D/g, '') })}
            />
            <button type="submit" className="neu-btn neu-btn-primary w-full text-xs">
              Save Delivery Address
            </button>
          </form>
        )}

        <div className="space-y-2.5 max-h-64 overflow-y-auto pr-1">
          {addresses.map((addr) => (
            <label
              key={addr.id}
              className={`block p-3.5 rounded-2xl cursor-pointer transition ${
                String(addr.id) === selectedAddrId ? 'neu-inset border border-[#3b5bdb]' : 'neu-card-sm'
              }`}
            >
              <div className="flex items-start gap-2.5">
                <input
                  type="radio"
                  name="ship_addr"
                  checked={String(addr.id) === selectedAddrId}
                  onChange={() => setSelectedAddrId(String(addr.id))}
                  className="mt-1"
                />
                <div className="text-xs space-y-0.5">
                  <div className="font-extrabold text-sm">{addr.label} · {addr.recipient_name}</div>
                  <div className="text-[#516078]">{addr.street}, {addr.city}, {addr.state} - <b>{addr.pincode}</b></div>
                  <div className="text-[#516078]">Tel: {addr.phone}</div>
                </div>
              </div>
            </label>
          ))}
          {addresses.length === 0 && !showNewAddr && (
            <div className="text-xs text-[#516078]">No saved addresses yet. Click "+ New Address" above.</div>
          )}
        </div>

        <div className="pt-3 border-t border-slate-300/60 space-y-2 text-sm">
          <div className="flex justify-between text-xs text-[#516078]">
            <span>Total Price (Incl. ₹{cart?.estimated_tax || '0.00'} GST)</span>
            <span>₹{Number(cart?.tax_inclusive_subtotal ?? cart?.subtotal ?? 0).toLocaleString('en-IN')}</span>
          </div>
          {cart?.is_b2b && Number(cart?.b2b_discount || 0) > 0 && (
            <div className="flex justify-between text-xs font-bold text-emerald-700">
              <span>B2B GST Exemption Discount (GSTIN Verified)</span>
              <span>-₹{Number(cart.b2b_discount).toLocaleString('en-IN')}</span>
            </div>
          )}
          <div className="flex justify-between font-black text-base pt-1 border-t border-slate-300/40">
            <span>Combined Payable Total</span>
            <span>₹{Number(cart?.payable_total ?? cart?.subtotal ?? 0).toLocaleString('en-IN')}</span>
          </div>
          <div className="text-[11px] text-[#516078] flex items-center gap-1.5">
            <ShieldCheck className="w-4 h-4 text-emerald-700 shrink-0" />
            <span>
              {cart?.is_b2b
                ? 'B2B GSTIN active: GST tax amount exempted on bills.'
                : 'Normal Buyer (B2C): inclusive GST price billed separately per seller; single combined payment.'}
            </span>
          </div>
        </div>

        <button
          type="button"
          disabled={busy || !cart?.items?.length || !selectedAddrId}
          onClick={handleInitiateCheckout}
          className="neu-btn neu-btn-primary w-full py-3.5 text-base"
        >
          {busy ? 'Acquiring 10m Stock Lock...' : 'Proceed & Lock Stock (10:00)'}
        </button>
      </div>
    </div>
  );
}
