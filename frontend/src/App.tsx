import { createBrowserRouter, Navigate } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { AppLayout } from './components/layout/AppLayout'
import AppPage from './pages/AppPage'
import NotFound from './pages/NotFound'
import Runs from './pages/Runs'
import Settings from './pages/Settings'

const router = createBrowserRouter([
  {
    path: '/',
    element: <AppLayout />,
    children: [
      { index: true, element: <Navigate to="/apps/relation_table" replace /> },
      { path: 'apps/:id', element: <AppPage /> },
      { path: 'runs', element: <Runs /> },
      { path: 'settings', element: <Settings /> },
      { path: '*', element: <NotFound /> },
    ],
  },
])

function App() {
  return <RouterProvider router={router} />
}

export default App
