/**
 * frontend/src/pages/storefront/StorefrontCatalog.jsx
 * Portal 1A: Global Catalog (zero pincode barrier) + Private Pincode Check
 * + Single-Business Cart Conflict Switch Modal.
 */
import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  MapPin,
  Package,
  Search,
  ShoppingCart,
  Store,
  Truck,
} from 'lucide-react';
import api, { extractApiError } from '../../api/client';
import { useAuth } from '../../context/AuthContext';

export default function StorefrontCatalog({ onCartUpdated }) {
  const { user } = useAuth();
  const navigate = useNavigate();

  const [products, setProducts] = useState([]);
  const [businesses, setBusinesses] = useState([]);
  const [loading, setLoading] = useState(true);
  const [pincode, setPincode] = useState('');
  const [filters, setFilters] = useState({
    search: '',
    business_id: '',
    category: '',
    sort: 'newest',
  });
  const [toast, setToast] = useState(null);
  const [cartQuantities, setCartQuantities] = useState({}); // product_id -> qty in cart

  const loadCartState = async () => {
    if (!user) {
      setCartQuantities({});
      return;
    }
    try {
      const res = await api.get('/api/orders/cart/');
      const map = {};
      (res.data?.items || []).forEach((it) => {
        map[it.product_id] = it.quantity;
      });
      setCartQuantities(map);
    } catch {
      setCartQuantities({});
    }
  };

  const loadBusinesses = async () => {
    try {
      const res = await api.get('/api/users/businesses/');
      setBusinesses(res.data || []);
    } catch {
      // Optional dropdown
    }
  };

  const loadCatalog = async (overridePin = pincode) => {
    setLoading(true);
    try {
      const params = { sort: filters.sort };
      if (filters.search.trim()) params.search = filters.search.trim();
      if (filters.business_id) params.business_id = filters.business_id;
      if (filters.category.trim()) params.category = filters.category.trim();
      if (/^\d{6}$/.test(overridePin.trim())) params.pincode = overridePin.trim();
      const res = await api.get('/api/orders/catalog/', { params });
      setProducts(res.data.results || []);
    } catch (err) {
      setToast({ type: 'error', text: extractApiError(err) });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadBusinesses();
    loadCatalog('');
  }, []);

  useEffect(() => {
    loadCartState();
  }, [user?.id, user?.role]);

  const handlePincodeSubmit = async (e) => {
    e.preventDefault();
    if (!/^\d{6}$/.test(pincode.trim())) {
      setToast({ type: 'error', text: 'Please enter a valid 6-digit Indian pincode.' });
      return;
    }
    if (user) {
      try {
        await api.post('/api/orders/cart/', { delivery_pincode: pincode.trim() });
      } catch {
        // Ignore if cart untouched
      }
    }
    loadCatalog(pincode.trim());
  };

  const addToCart = async (product) => {
    if (!user) {
      navigate('/login');
      return;
    }
    const currentQty = cartQuantities[product.id] || 0;
    const nextQty = Math.min(10, currentQty + 1);
    try {
      await api.post('/api/orders/cart/', {
        product_id: product.id,
        quantity: nextQty,
      });
      await loadCartState();
      setToast({
        type: 'success',
        text: currentQty > 0
          ? `Updated "${product.name}" in cart (${nextQty} pcs).`
          : `Added "${product.name}" to your cart.`,
      });
      if (onCartUpdated) onCartUpdated();
    } catch (err) {
      setToast({ type: 'error', text: extractApiError(err) });
    }
  };

  return (
    <div className="space-y-6">
      {/* Hero Banner & Delivery Pincode Checker */}
      <div className="neu-card p-5 sm:p-7 flex flex-col lg:flex-row lg:items-center justify-between gap-6">
        <div className="space-y-2 max-w-2xl">
          <span className="neu-badge text-[#3b5bdb]">MULTI-SELLER DIRECT FULFILLMENT</span>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight">
            Browse Products Nationwide &amp; Check Instant Pin Delivery
          </h1>
          <p className="text-sm text-[#516078]">
            Stock counts sync in real time across verified fulfillment hubs. Enter your 6-digit pincode optionally to verify doorstep speed before checkout.
          </p>
        </div>

        <form onSubmit={handlePincodeSubmit} className="flex flex-col sm:flex-row gap-2.5 shrink-0 w-full lg:w-auto">
          <div className="relative flex-1 sm:w-52">
            <MapPin className="w-4 h-4 text-[#3b5bdb] absolute left-3.5 top-3.5" />
            <input
              maxLength={6}
              className="neu-input pl-10"
              placeholder="Pincode (e.g. 110001)"
              value={pincode}
              onChange={(e) => setPincode(e.target.value.replace(/\D/g, ''))}
            />
          </div>
          <button type="submit" className="neu-btn neu-btn-primary">
            <Truck className="w-4 h-4" />
            <span>Check Availability</span>
          </button>
        </form>
      </div>

      {/* Filter Bar */}
      <div className="neu-card-sm p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-center">
        <div className="relative lg:col-span-2">
          <Search className="w-4 h-4 text-[#516078] absolute left-3.5 top-3.5" />
          <input
            className="neu-input pl-10"
            placeholder="Search products, SKU, brand..."
            value={filters.search}
            onChange={(e) => setFilters({ ...filters, search: e.target.value })}
            onKeyDown={(e) => e.key === 'Enter' && loadCatalog()}
          />
        </div>

        <select
          className="neu-input"
          value={filters.business_id}
          onChange={(e) => setFilters({ ...filters, business_id: e.target.value })}
        >
          <option value="">All Sellers</option>
          {businesses.map((b) => (
            <option key={b.id} value={b.id}>{b.name}</option>
          ))}
        </select>

        <select
          className="neu-input"
          value={filters.sort}
          onChange={(e) => setFilters({ ...filters, sort: e.target.value })}
        >
          <option value="newest">Newest Arrivals</option>
          <option value="price_asc">Price: Low to High</option>
          <option value="price_desc">Price: High to Low</option>
        </select>

        <button type="button" onClick={() => loadCatalog()} className="neu-btn neu-btn-primary w-full">
          Apply Filters
        </button>
      </div>

      {toast && (
        <div
          className={`p-4 rounded-2xl flex items-center justify-between gap-3 font-semibold text-sm ${
            toast.type === 'success'
              ? 'bg-emerald-100 text-emerald-900 border border-emerald-300'
              : 'bg-rose-100 text-rose-900 border border-rose-300'
          }`}
        >
          <div className="flex items-center gap-2">
            {toast.type === 'success' ? <CheckCircle2 className="w-5 h-5" /> : <AlertTriangle className="w-5 h-5" />}
            <span>{toast.text}</span>
          </div>
          <div className="flex items-center gap-2">
            {toast.type === 'success' && (
              <Link to="/cart" className="neu-btn py-1.5 px-3 text-xs">Go to Cart →</Link>
            )}
            <button onClick={() => setToast(null)} className="text-xs underline">Dismiss</button>
          </div>
        </div>
      )}

      {/* Product Grid */}
      {loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
          {[1, 2, 3].map((n) => (
            <div key={n} className="neu-card p-6 h-64 animate-pulse opacity-60" />
          ))}
        </div>
      ) : products.length === 0 ? (
        <div className="neu-card p-10 text-center space-y-2">
          <Package className="w-12 h-12 mx-auto text-[#516078]" />
          <h3 className="font-bold text-lg">No matching products found</h3>
          <p className="text-sm text-[#516078]">Try clearing filters or onboarding a seller with verified warehouse stock.</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
          {products.map((prod) => {
            const pin = prod.pincode_check;
            const outOfStock = !prod.global_in_stock || (pin && !pin.buyable);
            return (
              <div key={prod.id} className="neu-card p-5 flex flex-col justify-between gap-4">
                <div>
                  <div className="flex items-start justify-between gap-2 mb-3">
                    <span className="neu-badge bg-indigo-50 text-indigo-800">
                      <Store className="w-3 h-3" /> {prod.business_name}
                    </span>
                    <span
                      className={`neu-badge ${
                        prod.global_available > 5
                          ? 'bg-emerald-50 text-emerald-800'
                          : prod.global_available > 0
                          ? 'bg-amber-50 text-amber-800'
                          : 'bg-rose-50 text-rose-800'
                      }`}
                    >
                      {prod.global_available > 0 ? `${prod.global_available} in stock` : 'Out of Stock'}
                    </span>
                  </div>

                  <h3 className="text-lg font-extrabold leading-snug">{prod.name}</h3>
                  <div className="text-xs font-mono text-[#516078] mt-0.5">
                    SKU: {prod.sku} · {prod.category}
                  </div>
                  <p className="text-sm text-[#516078] mt-2 line-clamp-2">
                    {prod.description || 'Verified warehouse-stocked product ready for rapid fulfillment.'}
                  </p>
                </div>

                <div className="space-y-3 pt-2 border-t border-slate-300/60">
                  {pin && (
                    <div
                      className={`text-xs font-bold px-3 py-2 rounded-xl flex items-center gap-2 ${
                        pin.buyable ? 'bg-emerald-100/80 text-emerald-900' : 'bg-rose-100/80 text-rose-900'
                      }`}
                    >
                      <Truck className="w-4 h-4 shrink-0" />
                      {pin.buyable
                        ? `Deliverable to ${pincode} in ${pin.est_days} day(s) (Max ${pin.max_buy_qty})`
                        : `Not available for pincode ${pincode}`}
                    </div>
                  )}

                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <div className="text-2xl font-black">
                        ₹{Number(prod.price_with_tax ?? prod.price).toLocaleString('en-IN')}
                      </div>
                      <div className="text-[11px] font-semibold text-[#516078]">
                        Incl. {Number(prod.gst_rate)}% GST · B2B GSTIN discount at bill
                      </div>
                    </div>

                    {(() => {
                      const inCartQty = cartQuantities[prod.id] || 0;
                      if (outOfStock) {
                        return (
                          <button type="button" disabled className="neu-btn">
                            <ShoppingCart className="w-4 h-4" />
                            <span>Out of Stock</span>
                          </button>
                        );
                      }
                      if (inCartQty > 0) {
                        return (
                          <div className="flex items-center gap-2">
                            <Link to="/cart" className="neu-btn neu-btn-success text-xs px-3.5">
                              <CheckCircle2 className="w-4 h-4" />
                              <span>Added to Cart ({inCartQty})</span>
                            </Link>
                            <button
                              type="button"
                              disabled={inCartQty >= 10}
                              onClick={() => addToCart(prod, false)}
                              className="neu-btn px-3 text-xs font-extrabold"
                              title="Add 1 more unit to cart"
                            >
                              +1
                            </button>
                          </div>
                        );
                      }
                      return (
                        <button
                          type="button"
                          onClick={() => addToCart(prod, false)}
                          className="neu-btn neu-btn-primary"
                        >
                          <ShoppingCart className="w-4 h-4" />
                          <span>Add to Cart</span>
                        </button>
                      );
                    })()}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
