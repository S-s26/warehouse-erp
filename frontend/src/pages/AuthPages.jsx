/**
 * frontend/src/pages/AuthPages.jsx
 * Unified Neumorphism Login + B2C/B2B Customer Registration + Business SaaS Onboarding
 * with optional one-click demo credentials bar for fast testing across all 3 portals.
 */
import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Building2, KeyRound, ShieldAlert, UserCheck, UserPlus } from 'lucide-react';
import { extractApiError } from '../api/client';
import { getDefaultPortalPath, useAuth } from '../context/AuthContext';

const DEMO_ACCOUNTS = [
  { label: 'Buyer (Neha)', user: 'neha', role: 'Customer B2C' },
  { label: 'Buyer (Metro B2B)', user: 'metro_b2b', role: 'Customer GST' },
  { label: 'Biz Admin', user: 'tz_admin', role: 'All Warehouses' },
  { label: 'Delhi Manager', user: 'mgr_del', role: 'DEL_HUB Mgr' },
  { label: 'Supervisor', user: 'sup_del', role: 'Spot Verifier' },
  { label: 'Gate Receiver', user: 'rec_del', role: 'Floor Receiver' },
  { label: 'Order Picker', user: 'pick_del', role: 'DEL Picker' },
  { label: 'Jaipur Picker', user: 'pick_jai', role: 'JAI Picker' },
];

export default function AuthPages() {
  const { login, registerCustomer, registerBusiness, loading } = useAuth();
  const navigate = useNavigate();
  const [tab, setTab] = useState('login');
  const [error, setError] = useState('');

  // Login State
  const [loginForm, setLoginForm] = useState({ username: '', password: '' });

  // Customer Signup State
  const [custForm, setCustForm] = useState({
    username: '',
    email: '',
    first_name: '',
    last_name: '',
    phone_number: '',
    account_type: 'PERSONAL',
    company_name: '',
    tax_id: '',
    password: '',
    password2: '',
  });

  // Business Onboarding State
  const [bizForm, setBizForm] = useState({
    business_name: '',
    slug: '',
    gstin: '',
    registered_state: 'Delhi',
    registered_address: '',
    username: '',
    email: '',
    first_name: '',
    password: '',
  });

  const handleLogin = async (e) => {
    e.preventDefault();
    setError('');
    try {
      const user = await login(loginForm.username, loginForm.password);
      navigate(getDefaultPortalPath(user));
    } catch (err) {
      setError(extractApiError(err, 'Invalid username or password.'));
    }
  };

  const quickDemoLogin = async (username) => {
    setError('');
    try {
      const user = await login(username, 'Pass123!');
      navigate(getDefaultPortalPath(user));
    } catch (err) {
      setError(extractApiError(err, 'Seed demo accounts first: python manage.py seed_demo'));
    }
  };

  const handleCustRegister = async (e) => {
    e.preventDefault();
    setError('');
    try {
      const user = await registerCustomer({
        ...custForm,
        tax_id: custForm.account_type === 'BUSINESS' ? custForm.tax_id : null,
        company_name: custForm.account_type === 'BUSINESS' ? custForm.company_name : null,
      });
      navigate(getDefaultPortalPath(user));
    } catch (err) {
      setError(extractApiError(err));
    }
  };

  const handleBizRegister = async (e) => {
    e.preventDefault();
    setError('');
    try {
      const user = await registerBusiness(bizForm);
      navigate(getDefaultPortalPath(user));
    } catch (err) {
      setError(extractApiError(err));
    }
  };

  return (
    <div className="max-w-3xl mx-auto py-4">
      <div className="neu-card p-6 sm:p-8">
        <div className="text-center mb-6">
          <h1 className="text-2xl sm:text-3xl font-extrabold">Access OmniStock ERP</h1>
          <p className="text-sm text-[#516078] mt-1">
            Sign in to shop on the storefront, manage multi-hub operations, or enter Floor Worker Mode.
          </p>
        </div>

        {/* Mode Switch Tabs */}
        <div className="grid grid-cols-3 gap-2 sm:gap-3 mb-6">
          <button
            type="button"
            onClick={() => { setTab('login'); setError(''); }}
            className={`neu-btn text-xs sm:text-sm ${tab === 'login' ? 'neu-btn-primary' : ''}`}
          >
            <KeyRound className="w-4 h-4" />
            <span>Sign In</span>
          </button>
          <button
            type="button"
            onClick={() => { setTab('register'); setError(''); }}
            className={`neu-btn text-xs sm:text-sm ${tab === 'register' ? 'neu-btn-primary' : ''}`}
          >
            <UserPlus className="w-4 h-4" />
            <span>New Buyer</span>
          </button>
          <button
            type="button"
            onClick={() => { setTab('business'); setError(''); }}
            className={`neu-btn text-xs sm:text-sm ${tab === 'business' ? 'neu-btn-primary' : ''}`}
          >
            <Building2 className="w-4 h-4" />
            <span>Seller Onboard</span>
          </button>
        </div>

        {error && (
          <div className="mb-5 p-3.5 rounded-2xl bg-rose-100 border border-rose-300 text-rose-900 flex items-center gap-2.5 text-sm font-semibold">
            <ShieldAlert className="w-5 h-5 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {tab === 'login' && (
          <>
            <form onSubmit={handleLogin} className="space-y-4">
              <div>
                <label className="block text-xs font-bold uppercase text-[#516078] mb-1.5">
                  Username or Email
                </label>
                <input
                  required
                  className="neu-input"
                  placeholder="Enter username or email"
                  value={loginForm.username}
                  onChange={(e) => setLoginForm({ ...loginForm, username: e.target.value })}
                />
              </div>
              <div>
                <label className="block text-xs font-bold uppercase text-[#516078] mb-1.5">
                  Password
                </label>
                <input
                  required
                  type="password"
                  className="neu-input"
                  placeholder="••••••••"
                  value={loginForm.password}
                  onChange={(e) => setLoginForm({ ...loginForm, password: e.target.value })}
                />
              </div>
              <button disabled={loading} type="submit" className="neu-btn neu-btn-primary w-full py-3 text-base">
                {loading ? 'Signing in...' : 'Sign In Securely'}
              </button>
            </form>

            {/* Quick Demo Credentials Section */}
            <div className="mt-7 pt-6 border-t border-slate-300/60">
              <div className="flex items-center justify-between mb-3">
                <span className="text-xs font-extrabold uppercase tracking-wider text-[#516078]">
                  Quick Portal Demo Accounts (Password: Pass123!)
                </span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                {DEMO_ACCOUNTS.map((acc) => (
                  <button
                    key={acc.user}
                    type="button"
                    disabled={loading}
                    onClick={() => quickDemoLogin(acc.user)}
                    className="neu-btn flex-col py-2.5 px-2 h-auto text-center gap-0.5"
                  >
                    <UserCheck className="w-4 h-4 text-[#3b5bdb]" />
                    <span className="text-xs font-extrabold">{acc.label}</span>
                    <span className="text-[10px] text-[#516078] font-medium">{acc.role}</span>
                  </button>
                ))}
              </div>
            </div>
          </>
        )}

        {tab === 'register' && (
          <form onSubmit={handleCustRegister} className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-bold uppercase text-[#516078] mb-1">Username *</label>
                <input
                  required
                  className="neu-input"
                  value={custForm.username}
                  onChange={(e) => setCustForm({ ...custForm, username: e.target.value })}
                />
              </div>
              <div>
                <label className="block text-xs font-bold uppercase text-[#516078] mb-1">Email *</label>
                <input
                  required
                  type="email"
                  className="neu-input"
                  value={custForm.email}
                  onChange={(e) => setCustForm({ ...custForm, email: e.target.value })}
                />
              </div>
              <div>
                <label className="block text-xs font-bold uppercase text-[#516078] mb-1">First Name</label>
                <input
                  className="neu-input"
                  value={custForm.first_name}
                  onChange={(e) => setCustForm({ ...custForm, first_name: e.target.value })}
                />
              </div>
              <div>
                <label className="block text-xs font-bold uppercase text-[#516078] mb-1">Account Type</label>
                <select
                  className="neu-input"
                  value={custForm.account_type}
                  onChange={(e) => setCustForm({ ...custForm, account_type: e.target.value })}
                >
                  <option value="PERSONAL">Individual / B2C (No GST Required)</option>
                  <option value="BUSINESS">Business / B2B (With Optional GST Tax ID)</option>
                </select>
              </div>
            </div>

            {custForm.account_type === 'BUSINESS' && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 p-4 neu-inset">
                <div>
                  <label className="block text-xs font-bold uppercase text-[#516078] mb-1">Company Name</label>
                  <input
                    className="neu-input"
                    value={custForm.company_name}
                    onChange={(e) => setCustForm({ ...custForm, company_name: e.target.value })}
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold uppercase text-[#516078] mb-1">GSTIN / Tax ID (Optional)</label>
                  <input
                    className="neu-input"
                    placeholder="e.g. 07AABCM1234F1Z2"
                    value={custForm.tax_id}
                    onChange={(e) => setCustForm({ ...custForm, tax_id: e.target.value })}
                  />
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-bold uppercase text-[#516078] mb-1">Password (min 8 chars) *</label>
                <input
                  required
                  minLength={8}
                  type="password"
                  className="neu-input"
                  value={custForm.password}
                  onChange={(e) => setCustForm({ ...custForm, password: e.target.value })}
                />
              </div>
              <div>
                <label className="block text-xs font-bold uppercase text-[#516078] mb-1">Confirm Password *</label>
                <input
                  required
                  minLength={8}
                  type="password"
                  className="neu-input"
                  value={custForm.password2}
                  onChange={(e) => setCustForm({ ...custForm, password2: e.target.value })}
                />
              </div>
            </div>
            <button disabled={loading} type="submit" className="neu-btn neu-btn-primary w-full py-3">
              {loading ? 'Creating account...' : 'Create Buyer Account'}
            </button>
          </form>
        )}

        {tab === 'business' && (
          <form onSubmit={handleBizRegister} className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-bold uppercase text-[#516078] mb-1">Business Name *</label>
                <input
                  required
                  className="neu-input"
                  placeholder="Acme Logistics Pvt Ltd"
                  value={bizForm.business_name}
                  onChange={(e) => {
                    const name = e.target.value;
                    const autoSlug = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
                    setBizForm({ ...bizForm, business_name: name, slug: bizForm.slug || autoSlug });
                  }}
                />
              </div>
              <div>
                <label className="block text-xs font-bold uppercase text-[#516078] mb-1">Tenant Slug *</label>
                <input
                  required
                  className="neu-input"
                  placeholder="acme-logistics"
                  value={bizForm.slug}
                  onChange={(e) => setBizForm({ ...bizForm, slug: e.target.value })}
                />
              </div>
              <div>
                <label className="block text-xs font-bold uppercase text-[#516078] mb-1">Registered State (GST) *</label>
                <input
                  required
                  className="neu-input"
                  value={bizForm.registered_state}
                  onChange={(e) => setBizForm({ ...bizForm, registered_state: e.target.value })}
                />
              </div>
              <div>
                <label className="block text-xs font-bold uppercase text-[#516078] mb-1">GSTIN (Optional)</label>
                <input
                  className="neu-input"
                  placeholder="07AABCA1234E1Z5"
                  value={bizForm.gstin}
                  onChange={(e) => setBizForm({ ...bizForm, gstin: e.target.value })}
                />
              </div>
            </div>
            <div>
              <label className="block text-xs font-bold uppercase text-[#516078] mb-1">Registered Head Office Address *</label>
              <input
                required
                className="neu-input"
                value={bizForm.registered_address}
                onChange={(e) => setBizForm({ ...bizForm, registered_address: e.target.value })}
              />
            </div>

            <div className="pt-2 border-t border-slate-300/60 grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <label className="block text-xs font-bold uppercase text-[#516078] mb-1">Admin Username *</label>
                <input
                  required
                  className="neu-input"
                  value={bizForm.username}
                  onChange={(e) => setBizForm({ ...bizForm, username: e.target.value })}
                />
              </div>
              <div>
                <label className="block text-xs font-bold uppercase text-[#516078] mb-1">Admin Email *</label>
                <input
                  required
                  type="email"
                  className="neu-input"
                  value={bizForm.email}
                  onChange={(e) => setBizForm({ ...bizForm, email: e.target.value })}
                />
              </div>
              <div>
                <label className="block text-xs font-bold uppercase text-[#516078] mb-1">Password (8+ chars) *</label>
                <input
                  required
                  minLength={8}
                  type="password"
                  className="neu-input"
                  value={bizForm.password}
                  onChange={(e) => setBizForm({ ...bizForm, password: e.target.value })}
                />
              </div>
            </div>
            <button disabled={loading} type="submit" className="neu-btn neu-btn-success w-full py-3">
              {loading ? 'Provisioning SaaS Tenant...' : 'Launch Business Workspace'}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
