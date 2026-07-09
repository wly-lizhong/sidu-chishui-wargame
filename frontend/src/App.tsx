import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import Landing from './pages/Landing.tsx'
import CampaignLobby from './pages/CampaignLobby.tsx'
import StrategicTable from './pages/StrategicTable.tsx'
import WarCouncil from './pages/WarCouncil.tsx'
import TacticalTheater from './pages/TacticalTheater.tsx'
import ReplayReport from './pages/ReplayReport.tsx'
import PublicReplay from './pages/PublicReplay.tsx'
import Archive from './pages/Archive.tsx'
import Settings from './pages/Settings.tsx'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/lobby" element={<CampaignLobby />} />
        <Route path="/session/:id" element={<StrategicTable />} />
        <Route path="/session/:id/council" element={<WarCouncil />} />
        <Route path="/session/:id/theater" element={<TacticalTheater />} />
        <Route path="/session/:id/report" element={<ReplayReport />} />
        <Route path="/replay/:code" element={<PublicReplay />} />
        <Route path="/archive" element={<Archive />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
