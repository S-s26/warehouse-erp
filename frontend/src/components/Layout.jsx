/**
 * frontend/src/components/Layout.jsx
 * Responsive Neumorphism Shell adapting cleanly between Customer Storefront,
 * Manager/Supervisor Command Console, and Simplified Low-Literacy Floor App.
 */
import React, { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  Boxes,
  Building2,
  ClipboardCheck,
  HardHat,
  LogIn,
  LogOut,
  Menu,
  PackageCheck,
  ShoppingBag,
  ShoppingCart,
  Store,
  User,
  X,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export default function Layout({ children, cartCount = 0 }) {
  const { user, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);

  const isWorkerMode = user?.role === 'WORKER';
  const isManagerial = ['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER', 'SUPERVISOR'].includes(user?.role);
  const isStaffUser = isWorkerMode || isManagerial;
  const inWorkMode = location.pathname.startsWith('/manager') || location.pathname.startsWith('/floor');
  const workHomePath = isWorkerMode ? '/floor' : user?.role === 'SUPERVISOR' ? '/manager/verify' : '/manager';

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  const workNavItems = [];
  if (isManagerial) {
    workNavItems.push({ to: '/manager', label: 'Command Center', icon: Building2 });
    if (['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER'].includes(user?.role)) {
      workNavItems.push({ to: '/manager/catalog', label: 'Warehouses & Stock', icon: Boxes });
    }
    workNavItems.push({ to: '/manager/verify', label: 'Verify & Ledger', icon: ClipboardCheck });
    workNavItems.push({ to: '/manager/orders', label: 'Orders & Staff', icon: PackageCheck });
    if (user?.staff_assignment?.worker_duty && user.staff_assignment.worker_duty !== 'NONE') {
      workNavItems.push({ to: '/floor', label: 'Floor Mode', icon: HardHat });
    }
  } else if (isWorkerMode) {
    workNavItems.push({ to: '/floor', label: 'Floor Home', icon: HardHat });
  }

  const shopNavItems = [{ to: '/', label: 'Storefront', icon: Store }];
  if (user) {
    shopNavItems.push({ to: '/cart', label: `Cart${cartCount ? ` (${cartCount})` : ''}`, icon: ShoppingCart });
    shopNavItems.push({ to: '/my-orders', label: 'My Orders', icon: ShoppingBag });
    shopNavItems.push({ to: '/profile', label: 'Profile & Addresses', icon: User });
  }

  // Keep Navbar Focused: Guests/Customers see only Shop; Staff see Work OR Shop + 1 Mode-Switch button
  let navItems = shopNavItems;
  if (isStaffUser) {
    if (inWorkMode) {
      navItems = [
        ...workNavItems,
        { to: '/', label: 'Customer Shop', icon: Store, isSwitcher: true },
      ];
    } else {
      navItems = [
        ...shopNavItems,
        { to: workHomePath, label: isWorkerMode ? 'Floor Work' : 'Work Portal', icon: isWorkerMode ? HardHat : Building2, isSwitcher: true },
      ];
    }
  }

  return (
    <div className="min-h-screen flex flex-col bg-[#e6ebf2] text-[#162032]">
      {/* Top Neumorphic Header */}
      <header className="no-print sticky top-0 z-40 px-3 sm:px-6 pt-3 pb-2 bg-[#e6ebf2]/90 backdrop-blur-sm">
        <div className="max-w-7xl mx-auto neu-card-sm px-4 py-3 flex items-center justify-between gap-3">
          <Link to={isStaffUser && inWorkMode ? workHomePath : '/'} className="flex items-center gap-3 min-w-0">
            <div className="w-10 h-10 rounded-xl neu-btn-primary flex items-center justify-center shrink-0">
              <Boxes className="w-5 h-5 text-white" />
            </div>
            <div className="min-w-0">
              <div className="font-extrabold text-base sm:text-lg tracking-tight truncate">
                OmniStock ERP
              </div>
              <div className="text-[11px] font-semibold text-[#516078] truncate">
                {user?.business_name && inWorkMode
                  ? `${user.business_name}${user.staff_assignment ? ` • ${user.staff_assignment.warehouse_code}` : ''}`
                  : 'Distributed Warehouse Marketplace'}
              </div>
            </div>
          </Link>

          {/* Desktop Navigation */}
          <nav className="hidden lg:flex items-center gap-2">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = location.pathname === item.to;
              return (
                <Link
                  key={`${item.to}-${item.label}`}
                  to={item.to}
                  className={`neu-btn text-sm px-3.5 py-2 ${
                    item.isSwitcher
                      ? 'neu-btn-primary'
                      : active
                      ? 'neu-btn-active text-[#3b5bdb]'
                      : ''
                  }`}
                >
                  <Icon className="w-4 h-4" />
                  <span>{item.label}</span>
                </Link>
              );
            })}
          </nav>

          {/* Right Auth Action */}
          <div className="flex items-center gap-2">
            {user ? (
              <>
                <div className="hidden sm:flex flex-col items-end text-right mr-1">
                  <span className="text-xs font-extrabold">{user.first_name || user.username}</span>
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-800">
                    {user.role.replace(/_/g, ' ')}
                    {user.staff_assignment?.worker_duty && user.staff_assignment.worker_duty !== 'NONE'
                      ? ` · ${user.staff_assignment.worker_duty}`
                      : ''}
                  </span>
                </div>
                <button
                  onClick={handleLogout}
                  className="neu-btn px-3 py-2 text-rose-700"
                  title="Sign Out"
                >
                  <LogOut className="w-4 h-4" />
                  <span className="hidden sm:inline">Logout</span>
                </button>
              </>
            ) : (
              <Link to="/login" className="neu-btn neu-btn-primary text-sm">
                <LogIn className="w-4 h-4" />
                <span>Sign In</span>
              </Link>
            )}

            <button
              onClick={() => setMobileOpen(!mobileOpen)}
              className="lg:hidden neu-btn p-2.5"
              aria-label="Toggle Menu"
            >
              {mobileOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
            </button>
          </div>
        </div>

        {/* Mobile Drawer */}
        {mobileOpen && (
          <div className="lg:hidden max-w-7xl mx-auto mt-2 neu-card-sm p-3 flex flex-col gap-2">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = location.pathname === item.to;
              return (
                <Link
                  key={`mob-${item.to}-${item.label}`}
                  to={item.to}
                  onClick={() => setMobileOpen(false)}
                  className={`neu-btn justify-start ${
                    item.isSwitcher
                      ? 'neu-btn-primary'
                      : active
                      ? 'neu-btn-active text-[#3b5bdb]'
                      : ''
                  }`}
                >
                  <Icon className="w-5 h-5" />
                  <span>{item.label}</span>
                </Link>
              );
            })}
          </div>
        )}
      </header>

      <main className="flex-1 w-full max-w-7xl mx-auto px-3 sm:px-6 py-4 sm:py-6">
        {children}
      </main>
    </div>
  );
}
