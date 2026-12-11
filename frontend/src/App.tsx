import { Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import Overview from './pages/Overview'
import Scanner from './pages/Scanner'
import Wallets from './pages/Wallets'
import WalletDetail from './pages/WalletDetail'
import Matches from './pages/Matches'
import Positions from './pages/Positions'
import Trades from './pages/Trades'
import QuantLab from './pages/QuantLab'
import Orders from './pages/Orders'
import Settings from './pages/Settings'
import Logs from './pages/Logs'

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Overview />} />
        <Route path="scanner" element={<Scanner />} />
        <Route path="wallets" element={<Wallets />} />
        <Route path="wallets/:address" element={<WalletDetail />} />
        <Route path="matches" element={<Matches />} />
        <Route path="positions" element={<Positions />} />
        <Route path="trades" element={<Trades />} />
        <Route path="quant" element={<QuantLab />} />
        <Route path="orders" element={<Orders />} />
        <Route path="settings" element={<Settings />} />
        <Route path="logs" element={<Logs />} />
      </Route>
    </Routes>
  )
}
