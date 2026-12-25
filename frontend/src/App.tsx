import { createBrowserRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { AppLayout } from './components/layout/AppLayout'
import AppPage from './pages/AppPage'
import NotFound from './pages/NotFound'
import Overview from './pages/Overview'
import Runs from './pages/Runs'
import Settings from './pages/Settings'

const router = createBrowserRouter([
  {
    path: '/',
    element: <AppLayout />,
    children: [
      { index: true, element: <Overview /> },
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
