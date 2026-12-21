/**
 * frontend/src/App.jsx
 * Top-level Router connecting all 3 Role-Based Portals inside our Neumorphism Shell.
 */
import React, { useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import api from './api/client';
import Layout from './components/Layout';
import { AuthProvider, getDefaultPortalPath, useAuth } from './context/AuthContext';
import AuthPages from './pages/AuthPages';
import FloorAppHome from './pages/floor/FloorAppHome';
import FloorPickAndPack from './pages/floor/FloorPickAndPack';
import ManagerCommandCenter from './pages/manager/ManagerCommandCenter';
import OrdersAndStaff from './pages/manager/OrdersAndStaff';
import VerificationAndLedger from './pages/manager/VerificationAndLedger';
import WarehousesStockAndPOs from './pages/manager/WarehousesStockAndPOs';
import CartAndCheckout from './pages/storefront/CartAndCheckout';
import { MyOrdersPage, ProfileAndAddressesPage } from './pages/storefront/CustomerOrdersAndProfile';
import StorefrontCatalog from './pages/storefront/StorefrontCatalog';

function RequireAuth({ children, roles }) {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !roles.includes(user.role)) {
    return <Navigate to={getDefaultPortalPath(user)} replace />;
  }
  return children;
}

function AppRoutes() {
  const { user } = useAuth();
  const [cartCount, setCartCount] = useState(0);

  const refreshCartCount = async () => {
    if (!user) {
      setCartCount(0);
      return;
    }
    try {
      const res = await api.get('/api/orders/cart/');
      const total = (res.data?.items || []).reduce((acc, it) => acc + it.quantity, 0);
      setCartCount(total);
    } catch {
      setCartCount(0);
    }
  };

  useEffect(() => {
    refreshCartCount();
  }, [user?.id, user?.role]);

  return (
    <Layout cartCount={cartCount}>
      <Routes>
        {/* Portal 1: Storefront */}
        <Route path="/" element={<StorefrontCatalog onCartUpdated={refreshCartCount} />} />
        <Route path="/login" element={<AuthPages />} />
        <Route
          path="/cart"
          element={
            <RequireAuth>
              <CartAndCheckout onCartUpdated={refreshCartCount} />
            </RequireAuth>
          }
        />
        <Route
          path="/my-orders"
          element={
            <RequireAuth>
              <MyOrdersPage />
            </RequireAuth>
          }
        />
        <Route
          path="/profile"
          element={
            <RequireAuth>
              <ProfileAndAddressesPage />
            </RequireAuth>
          }
        />

        {/* Portal 2: Manager / Business Admin / Supervisor */}
        <Route
          path="/manager"
          element={
            <RequireAuth roles={['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER', 'SUPERVISOR']}>
              <ManagerCommandCenter />
            </RequireAuth>
          }
        />
        <Route
          path="/manager/catalog"
          element={
            <RequireAuth roles={['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER']}>
              <WarehousesStockAndPOs />
            </RequireAuth>
          }
        />
        <Route
          path="/manager/verify"
          element={
            <RequireAuth roles={['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER', 'SUPERVISOR']}>
              <VerificationAndLedger />
            </RequireAuth>
          }
        />
        <Route
          path="/manager/orders"
          element={
            <RequireAuth roles={['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER', 'SUPERVISOR']}>
              <OrdersAndStaff />
            </RequireAuth>
          }
        />

        {/* Portal 3: Simplified Floor Worker App */}
        <Route
          path="/floor"
          element={
            <RequireAuth roles={['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER', 'SUPERVISOR', 'WORKER']}>
              <FloorAppHome />
            </RequireAuth>
          }
        />
        <Route
          path="/floor/pack"
          element={
            <RequireAuth roles={['BUSINESS_ADMIN', 'WAREHOUSE_MANAGER', 'SUPERVISOR', 'WORKER']}>
              <FloorPickAndPack />
            </RequireAuth>
          }
        />

        <Route path="*" element={<Navigate to={getDefaultPortalPath(user)} replace />} />
      </Routes>
    </Layout>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </AuthProvider>
  );
}
