/**
 * frontend/src/pages/manager/WarehousesStockAndPOs.jsx
 * Portal 2B: Multi-Tab Management of Warehouses, Serviceable Pincodes, Bins + Stickers,
 * Product Catalog + Auto-QR Stickers, and Expected Inbound PO Scheduling.
 */
import React, { useEffect, useState } from 'react';
import { Boxes, ClipboardList, MapPin, Printer, Tag, Trash2, Warehouse } from 'lucide-react';
import api, { extractApiError } from '../../api/client';
import BarcodeSticker from '../../components/BarcodeSticker';
import { useAuth } from '../../context/AuthContext';

export default function WarehousesStockAndPOs() {
  const { user } = useAuth();
  const isBizAdmin = user?.role === 'BUSINESS_ADMIN';

  const [tab, setTab] = useState('products');
  const [warehouses, setWarehouses] = useState([]);
  const [pincodes, setPincodes] = useState([]);
  const [bins, setBins] = useState([]);
  const [products, setProducts] = useState([]);
  const [pos, setPos] = useState([]);
  const [msg, setMsg] = useState('');

  // Forms
  const [whForm, setWhForm] = useState({ name: '', code: '', address: '', city: '', state: 'Delhi', pincode: '' });
  const [pinForm, setPinForm] = useState({ warehouse: '', pincode: '', priority: 1, estimated_days: 2 });
  const [binForm, setBinForm] = useState({ warehouse: '', aisle: 'A1', rack: '01', bin_number: '01' });
  const [prodForm, setProdForm] = useState({ sku: '', barcode: '', name: '', category: 'General', price: '', gst_rate: '18.00', description: '' });
  const [poForm, setPoForm] = useState({ warehouse_id: '', po_number: '', supplier_name: '', product_id: '', expected_qty: 10 });

  const loadAll = async () => {
    try {
      const [w, b, p, poList] = await Promise.all([
        api.get('/api/inventory/warehouses/'),
        api.get('/api/inventory/bins/'),
        api.get('/api/inventory/products/'),
        api.get('/api/inventory/pos/'),
      ]);
      const whData = w.data || [];
      setWarehouses(whData);
      setBins(b.data || []);
      setProducts(p.data || []);
      setPos(poList.data || []);
      if (whData.length > 0 && !binForm.warehouse) {
        const defaultWh = user?.staff_assignment?.warehouse_id || whData[0].id;
        setBinForm((f) => ({ ...f, warehouse: String(defaultWh) }));
        setPinForm((f) => ({ ...f, warehouse: String(defaultWh) }));
        setPoForm((f) => ({ ...f, warehouse_id: String(defaultWh) }));
      }
      if (p.data?.length > 0 && !poForm.product_id) {
        setPoForm((f) => ({ ...f, product_id: String(p.data[0].id) }));
      }
      if (isBizAdmin) {
        const pinRes = await api.get('/api/inventory/pincodes/');
        setPincodes(pinRes.data || []);
      }
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const submitForm = async (fn) => {
    setMsg('');
    try {
      await fn();
      await loadAll();
    } catch (err) {
      setMsg(extractApiError(err));
    }
  };

  return (
    <div className="space-y-6">
      <div className="no-print neu-card p-4 sm:p-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          <button onClick={() => setTab('products')} className={`neu-btn text-xs ${tab === 'products' ? 'neu-btn-primary' : ''}`}>
            <Tag className="w-4 h-4" /> Products &amp; QR Stickers
          </button>
          <button onClick={() => setTab('pos')} className={`neu-btn text-xs ${tab === 'pos' ? 'neu-btn-primary' : ''}`}>
            <ClipboardList className="w-4 h-4" /> Expected POs
          </button>
          <button onClick={() => setTab('bins')} className={`neu-btn text-xs ${tab === 'bins' ? 'neu-btn-primary' : ''}`}>
            <Boxes className="w-4 h-4" /> Shelf Bins
          </button>
          <button onClick={() => setTab('warehouses')} className={`neu-btn text-xs ${tab === 'warehouses' ? 'neu-btn-primary' : ''}`}>
            <Warehouse className="w-4 h-4" /> Hubs &amp; Pincodes
          </button>
        </div>

        <button onClick={() => window.print()} className="neu-btn text-xs">
          <Printer className="w-4 h-4" /> Print Visible Stickers
        </button>
      </div>

      {msg && <div className="no-print p-3.5 rounded-2xl bg-indigo-100 text-indigo-950 font-semibold text-sm">{msg}</div>}

      {/* TAB 1: PRODUCTS + AUTO QR STICKERS */}
      {tab === 'products' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              submitForm(async () => {
                await api.post('/api/inventory/products/', prodForm);
                setProdForm({ sku: '', barcode: '', name: '', category: 'General', price: '', gst_rate: '18.00', description: '' });
                setMsg('Product added cleanly! Auto-QR generated if barcode left blank.');
              });
            }}
            className="no-print neu-card p-5 space-y-3 h-fit"
          >
            <h2 className="text-lg font-extrabold">Add Catalog Product</h2>
            <input required className="neu-input" placeholder="Product Name *" value={prodForm.name} onChange={(e) => setProdForm({ ...prodForm, name: e.target.value })} />
            <div className="grid grid-cols-2 gap-2">
              <input required className="neu-input" placeholder="SKU (e.g. USB-09) *" value={prodForm.sku} onChange={(e) => setProdForm({ ...prodForm, sku: e.target.value.toUpperCase() })} />
              <input className="neu-input" placeholder="Barcode (blank=Auto QR)" value={prodForm.barcode} onChange={(e) => setProdForm({ ...prodForm, barcode: e.target.value })} />
            </div>
            <div className="grid grid-cols-3 gap-2">
              <input required type="number" step="0.01" className="neu-input" placeholder="Price ₹ *" value={prodForm.price} onChange={(e) => setProdForm({ ...prodForm, price: e.target.value })} />
              <input required type="number" step="0.01" className="neu-input" placeholder="GST %" value={prodForm.gst_rate} onChange={(e) => setProdForm({ ...prodForm, gst_rate: e.target.value })} />
              <input className="neu-input" placeholder="Category" value={prodForm.category} onChange={(e) => setProdForm({ ...prodForm, category: e.target.value })} />
            </div>
            <button type="submit" className="neu-btn neu-btn-primary w-full">Save Product</button>
          </form>

          <div className="lg:col-span-2 grid grid-cols-1 sm:grid-cols-2 gap-4">
            {products.map((p) => (
              <BarcodeSticker
                key={p.id}
                code={p.barcode}
                title={`${p.name} (₹${p.price})`}
                subtitle={`SKU: ${p.sku} · GST ${p.gst_rate}% ${p.is_auto_barcode ? '· Auto-QR' : ''}`}
              />
            ))}
          </div>
        </div>
      )}

      {/* TAB 2: EXPECTED INBOUND POs */}
      {tab === 'pos' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              submitForm(async () => {
                await api.post('/api/inventory/pos/', {
                  warehouse_id: Number(poForm.warehouse_id),
                  po_number: poForm.po_number,
                  supplier_name: poForm.supplier_name,
                  items: [{ product_id: Number(poForm.product_id), expected_qty: Number(poForm.expected_qty) }],
                });
                setPoForm((f) => ({ ...f, po_number: '', supplier_name: '' }));
                setMsg('Expected PO scheduled! Gate Receiver can now scan incoming boxes.');
              });
            }}
            className="neu-card p-5 space-y-3 h-fit"
          >
            <h2 className="text-lg font-extrabold">Schedule Expected PO</h2>
            <select required className="neu-input" value={poForm.warehouse_id} onChange={(e) => setPoForm({ ...poForm, warehouse_id: e.target.value })}>
              <option value="">Select Receiving Hub</option>
              {warehouses.map((w) => <option key={w.id} value={w.id}>{w.code} — {w.name}</option>)}
            </select>
            <input required className="neu-input" placeholder="PO Number (e.g. PO-2026-88)" value={poForm.po_number} onChange={(e) => setPoForm({ ...poForm, po_number: e.target.value.toUpperCase() })} />
            <input required className="neu-input" placeholder="Supplier Name" value={poForm.supplier_name} onChange={(e) => setPoForm({ ...poForm, supplier_name: e.target.value })} />
            <select required className="neu-input" value={poForm.product_id} onChange={(e) => setPoForm({ ...poForm, product_id: e.target.value })}>
              <option value="">Select Expected Product</option>
              {products.map((p) => <option key={p.id} value={p.id}>{p.sku} — {p.name}</option>)}
            </select>
            <input required type="number" min={1} className="neu-input" placeholder="Expected Units" value={poForm.expected_qty} onChange={(e) => setPoForm({ ...poForm, expected_qty: e.target.value })} />
            <button type="submit" className="neu-btn neu-btn-primary w-full">Schedule Gate Arrival</button>
          </form>

          <div className="lg:col-span-2 space-y-3">
            {pos.map((po) => (
              <div key={po.id} className="neu-card p-4 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="font-extrabold">{po.po_number} · {po.supplier_name}</div>
                    <div className="text-xs text-[#516078]">Hub: {po.warehouse_code}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="neu-badge bg-indigo-100 text-indigo-900">{po.status}</span>
                    {['EXPECTED', 'PARTIALLY_RECEIVED'].includes(po.status) && (
                      <button
                        onClick={() => submitForm(() => api.post(`/api/inventory/pos/${po.id}/short-close/`))}
                        className="neu-btn py-1 px-2.5 text-xs"
                      >
                        Short-Close
                      </button>
                    )}
                  </div>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
                  {(po.items || []).map((it) => (
                    <div key={it.id} className="neu-inset p-2.5 text-xs">
                      <div className="font-bold">{it.product_name} ({it.product_sku})</div>
                      <div className="text-[#516078]">
                        Received: <b>{it.received_good_qty}/{it.expected_qty}</b> · Damaged: {it.damaged_at_gate_qty} · Code: <span className="font-mono">{it.product_barcode}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* TAB 3: SHELF BINS */}
      {tab === 'bins' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              submitForm(async () => {
                await api.post('/api/inventory/bins/', binForm);
                setMsg('Bin location created with scannable Bin QR.');
              });
            }}
            className="no-print neu-card p-5 space-y-3 h-fit"
          >
            <h2 className="text-lg font-extrabold">Create Shelf Bin</h2>
            <select required className="neu-input" value={binForm.warehouse} onChange={(e) => setBinForm({ ...binForm, warehouse: e.target.value })}>
              {warehouses.map((w) => <option key={w.id} value={w.id}>{w.code} — {w.name}</option>)}
            </select>
            <div className="grid grid-cols-3 gap-2">
              <input required className="neu-input" placeholder="Aisle (A1)" value={binForm.aisle} onChange={(e) => setBinForm({ ...binForm, aisle: e.target.value.toUpperCase() })} />
              <input required className="neu-input" placeholder="Rack (01)" value={binForm.rack} onChange={(e) => setBinForm({ ...binForm, rack: e.target.value.toUpperCase() })} />
              <input required className="neu-input" placeholder="Bin (01)" value={binForm.bin_number} onChange={(e) => setBinForm({ ...binForm, bin_number: e.target.value.toUpperCase() })} />
            </div>
            <button type="submit" className="neu-btn neu-btn-primary w-full">Create Bin Location</button>
          </form>

          <div className="lg:col-span-2 grid grid-cols-1 sm:grid-cols-2 gap-4">
            {bins.map((b) => (
              <BarcodeSticker
                key={b.id}
                compact
                code={b.bin_code}
                title={`Shelf ${b.aisle}-${b.rack}-${b.bin_number}`}
                subtitle={`Warehouse: ${b.warehouse_code}`}
              />
            ))}
          </div>
        </div>
      )}

      {/* TAB 4: WAREHOUSES & PINCODES */}
      {tab === 'warehouses' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="neu-card p-5 space-y-4">
            <h2 className="text-lg font-extrabold">Fulfillment Warehouses</h2>
            {isBizAdmin && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  submitForm(async () => {
                    await api.post('/api/inventory/warehouses/', whForm);
                    setWhForm({ name: '', code: '', address: '', city: '', state: 'Delhi', pincode: '' });
                    setMsg('Warehouse created!');
                  });
                }}
                className="neu-inset p-3.5 space-y-2.5"
              >
                <div className="grid grid-cols-2 gap-2">
                  <input required className="neu-input py-2 text-sm" placeholder="Hub Name" value={whForm.name} onChange={(e) => setWhForm({ ...whForm, name: e.target.value })} />
                  <input required className="neu-input py-2 text-sm" placeholder="Code (BLR_HUB)" value={whForm.code} onChange={(e) => setWhForm({ ...whForm, code: e.target.value.toUpperCase() })} />
                </div>
                <input required className="neu-input py-2 text-sm" placeholder="Address" value={whForm.address} onChange={(e) => setWhForm({ ...whForm, address: e.target.value })} />
                <div className="grid grid-cols-3 gap-2">
                  <input required className="neu-input py-2 text-sm" placeholder="City" value={whForm.city} onChange={(e) => setWhForm({ ...whForm, city: e.target.value })} />
                  <input required className="neu-input py-2 text-sm" placeholder="State (GST)" value={whForm.state} onChange={(e) => setWhForm({ ...whForm, state: e.target.value })} />
                  <input required maxLength={6} className="neu-input py-2 text-sm" placeholder="Pincode" value={whForm.pincode} onChange={(e) => setWhForm({ ...whForm, pincode: e.target.value.replace(/\D/g, '') })} />
                </div>
                <button type="submit" className="neu-btn neu-btn-primary w-full text-xs">Add Fulfillment Warehouse</button>
              </form>
            )}
            <div className="space-y-2.5">
              {warehouses.map((w) => (
                <div key={w.id} className="neu-card-sm p-3.5 flex items-center justify-between text-sm">
                  <div>
                    <div className="font-extrabold">{w.code} — {w.name}</div>
                    <div className="text-xs text-[#516078]">{w.city}, {w.state} ({w.pincode})</div>
                  </div>
                  <span className={`neu-badge ${w.is_active ? 'bg-emerald-100 text-emerald-900' : 'bg-slate-200'}`}>
                    {w.is_active ? 'Active' : 'Inactive'}
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div className="neu-card p-5 space-y-4">
            <h2 className="text-lg font-extrabold flex items-center gap-2">
              <MapPin className="w-5 h-5 text-[#3b5bdb]" /> Serviceable Pincode Routing
            </h2>
            {isBizAdmin && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  submitForm(async () => {
                    await api.post('/api/inventory/pincodes/', pinForm);
                    setPinForm((f) => ({ ...f, pincode: '' }));
                    setMsg('Pincode route synced to Redis!');
                  });
                }}
                className="neu-inset p-3.5 grid grid-cols-2 sm:grid-cols-4 gap-2"
              >
                <select className="neu-input py-2 text-xs sm:col-span-2" value={pinForm.warehouse} onChange={(e) => setPinForm({ ...pinForm, warehouse: e.target.value })}>
                  {warehouses.map((w) => <option key={w.id} value={w.id}>{w.code}</option>)}
                </select>
                <input required maxLength={6} className="neu-input py-2 text-xs" placeholder="6-digit Pin" value={pinForm.pincode} onChange={(e) => setPinForm({ ...pinForm, pincode: e.target.value.replace(/\D/g, '') })} />
                <input required type="number" min={1} className="neu-input py-2 text-xs" placeholder="Priority" value={pinForm.priority} onChange={(e) => setPinForm({ ...pinForm, priority: e.target.value })} />
                <button type="submit" className="neu-btn neu-btn-primary text-xs col-span-2 sm:col-span-4">Map Delivery Pincode</button>
              </form>
            )}
            <div className="space-y-2 max-h-72 overflow-y-auto">
              {pincodes.map((pm) => (
                <div key={pm.id} className="neu-card-sm p-3 flex items-center justify-between text-xs">
                  <span>
                    Pin <b>{pm.pincode}</b> → <b>{pm.warehouse_code}</b> (Priority #{pm.priority}, {pm.estimated_days}d)
                  </span>
                  {isBizAdmin && (
                    <button onClick={() => submitForm(() => api.delete(`/api/inventory/pincodes/${pm.id}/`))} className="text-rose-600 p-1">
                      <Trash2 className="w-4 h-4" />
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
