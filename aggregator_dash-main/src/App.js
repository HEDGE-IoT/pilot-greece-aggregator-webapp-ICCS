import { Route, Routes } from 'react-router-dom';
import { ThemeProvider, createTheme } from '@mui/material/styles';
import axios from "axios";
import '@fontsource/nebula-sans/300.css';
import '@fontsource/nebula-sans/400.css';
import '@fontsource/nebula-sans/500.css';
import '@fontsource/nebula-sans/600.css';
import '@fontsource/nebula-sans/700.css';
import '@fontsource/nebula-sans/900.css';

// Legacy homepage — kept for reference; restore route below if needed
// import Homepage from "./pages/Homepage";
import HomepageModern from "./pages/HomepageModern";
import Layout from "./Layout/Layout";
import Overview from "./pages/Overview";
import RealTimeMonitoring from "./pages/RealTimeMonitoring";
import HistoricalStatistics from "./pages/HistoricalStatistics";
import Forecasts from "./pages/Forecasts";
import NotFound from "./pages/NotFound";
import FlexibilityScenarios from "./pages/FlexibilityScenarios";
import Flexibility from "./pages/Flexibility";

// Dashboard theme setup here
// You can set your colors in order to be reusable
const theme = createTheme({
    palette: {
        primary: {
            main: '#36B880',
        },
        secondary: {
            main: '#FFC60B',
        },
        gradient: {
            main: `linear-gradient(to right, #36B880, #FFC60B)`
        },
        fancyInverted: {
            main: `linear-gradient(to right, #FFC60B, #36B880)`
        },
        middle: {
            main: '#0A6BAC'
        }
    },
    typography: {
        fontFamily: [
            '"Nebula Sans"',
            'Segoe UI',
            'Roboto',
            'sans-serif',
        ].join(','),
    }
});

function App() {
    // Including here any configuration for axios
    // Set here the base url of the backend - if applicable
    axios.defaults.baseURL = process.env.REACT_APP_API_URL || 'https://aggregator.hedgeiot.epu.ntua.gr/api';
    // Set here any default headers - in the line below, the access token of Keycloak is inserted in each axios REST API call
    // axios.defaults.headers.common['Authorization'] = `Bearer ${keycloak.token}` || '';
    return (
        <ThemeProvider theme={theme}>
            <Layout>
                <Routes>
                    <Route path="/" element={<HomepageModern />} />
                    {/* Legacy homepage — component retained in pages/Homepage.js
                    <Route path="/" element={<Homepage />} />
                    <Route path="/homepage-preview" element={<HomepageModern />} />
                    */}
                    <Route path="/overview" element={<Overview />} />
                    <Route path="/monitoring" element={<RealTimeMonitoring />} />
                    <Route path="/historical" element={<HistoricalStatistics />} />
                    <Route path="/forecasts" element={<Forecasts />} />
                    <Route path="/flexibility" element={<Flexibility />} />
                    <Route path="/flexibility-scenarios" element={<FlexibilityScenarios />} />
                    {/* Catch-all route for non-existent pages */}
                    <Route path="*" element={<NotFound />} />
                </Routes>
            </Layout>
        </ThemeProvider>
    );
}

export default App;
