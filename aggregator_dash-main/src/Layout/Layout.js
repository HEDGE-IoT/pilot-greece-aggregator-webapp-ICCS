import React, { useEffect, useState } from 'react';
import { useTheme, alpha } from '@mui/material/styles';
import { useKeycloak } from "@react-keycloak/web";
import { useLocation, useNavigate } from 'react-router-dom';

import Box from '@mui/material/Box';
import Grid from '@mui/material/Grid';
import Drawer from '@mui/material/Drawer';
import CssBaseline from '@mui/material/CssBaseline';
import Toolbar from '@mui/material/Toolbar';
import List from '@mui/material/List';
import Typography from '@mui/material/Typography';
import Divider from '@mui/material/Divider';
import Stack from '@mui/material/Stack';
import IconButton from '@mui/material/IconButton';
import ListItem from '@mui/material/ListItem';
import ListItemButton from '@mui/material/ListItemButton';
import ListItemIcon from '@mui/material/ListItemIcon';
import ListItemText from '@mui/material/ListItemText';

import MenuIcon from '@mui/icons-material/Menu';
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft';
import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import HomeIcon from '@mui/icons-material/Home';
import DashboardIcon from '@mui/icons-material/Dashboard';
import SsidChartIcon from '@mui/icons-material/SsidChart';
import HistoryIcon from '@mui/icons-material/History';
import UpdateIcon from '@mui/icons-material/Update';
import LoginIcon from '@mui/icons-material/Login';
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome';

import { Main, AppBar, DrawerHeader, Footer } from '../components/LayoutComponents';
import FooterContent from '../components/FooterContent';
import MenuButton from "./MenuButton";

import { appbarMenuButtonItems } from "./appbarMenuButtonItems";

const drawerWidth = 275;

const authenticatedNav = () => ([
    { title: 'Homepage', icon: <HomeIcon />, path: '/' },
    { title: 'Overview', icon: <DashboardIcon />, path: '/overview' },
    { title: 'Real-Time Monitoring', icon: <SsidChartIcon />, path: '/monitoring' },
    { title: 'Historical Statistics', icon: <HistoryIcon />, path: '/historical' },
    { title: 'Forecasts', icon: <UpdateIcon />, path: '/forecasts' },
    { title: 'Flexibility Dashboard', icon: <AutoAwesomeIcon />, path: '/flexibility' },
]);

const guestNav = (keycloak) => ([
    { title: 'Homepage', icon: <HomeIcon />, path: '/' },
    { title: 'Sign In', icon: <LoginIcon />, onClick: () => keycloak.login(), path: '' },
]);

export default function Layout({ children }) {
    const { keycloak, initialized } = useKeycloak();
    const theme = useTheme();
    const [open, setOpen] = useState(false);
    const location = useLocation();
    const navigate = useNavigate();

    const handleDrawerOpen = () => setOpen(true);
    const handleDrawerClose = () => setOpen(false);

    // Highcharts (and similar) miss CSS margin/width transitions — force a reflow after the drawer animates
    useEffect(() => {
        const duration = open
            ? theme.transitions.duration.enteringScreen
            : theme.transitions.duration.leavingScreen;

        const mid = window.setTimeout(() => {
            window.dispatchEvent(new Event('resize'));
        }, duration / 2);

        const end = window.setTimeout(() => {
            window.dispatchEvent(new Event('resize'));
        }, duration + 50);

        return () => {
            window.clearTimeout(mid);
            window.clearTimeout(end);
        };
    }, [open, theme.transitions.duration.enteringScreen, theme.transitions.duration.leavingScreen]);

    const [navItems, setNavItems] = useState(() => authenticatedNav());

    useEffect(() => {
        if (keycloak.authenticated) {
            setNavItems(authenticatedNav());
        } else {
            setNavItems(guestNav(keycloak));
        }
    }, [keycloak, initialized]);

    const handleSignOut = () => {
        keycloak.logout({
            redirectUri: `${window.location.origin}/`,
        });
    };

    const isActive = (path) => path && location.pathname === path;

    return (
        <>
            <Box sx={{ display: 'flex', minHeight: `calc(100vh - 60px)` }}>
                <CssBaseline />
                <AppBar position="fixed" open={open}>
                    <Toolbar>
                        <Grid container alignItems="center">
                            <Grid item>
                                <Stack direction={'row'} alignItems="center">
                                    <IconButton
                                        color="inherit"
                                        aria-label="open drawer"
                                        onClick={handleDrawerOpen}
                                        edge="start"
                                        sx={{ mr: 2, color: 'white', ...(open && { display: 'none' }) }}
                                    >
                                        <MenuIcon />
                                    </IconButton>
                                    <Box
                                        component="img"
                                        src="/favicon.ico"
                                        alt="HedgeIoT"
                                        sx={{ height: 32, width: 32, mr: 1.5, display: 'block' }}
                                    />
                                    <Typography color={'white'} variant={'h5'} fontWeight={600}>
                                        Energy Aggregator Dashboard
                                    </Typography>
                                </Stack>
                            </Grid>

                            {keycloak.authenticated === true && <>
                                <Typography
                                    sx={{ ml: 'auto' }}
                                    style={{ color: 'white' }}
                                >
                                    Welcome, {keycloak?.tokenParsed?.preferred_username}
                                </Typography>
                                <MenuButton subLinks={appbarMenuButtonItems} signout={handleSignOut} />
                            </>}
                        </Grid>
                    </Toolbar>
                </AppBar>

                <Drawer
                    sx={{
                        width: drawerWidth,
                        flexShrink: 0,
                        '& .MuiDrawer-paper': {
                            width: drawerWidth,
                            boxSizing: 'border-box',
                            borderRight: 'none',
                            background: `linear-gradient(180deg, ${alpha(theme.palette.primary.main, 0.06)} 0%, #ffffff 28%, #f8fafb 100%)`,
                            boxShadow: '4px 0 24px rgba(15, 40, 35, 0.06)',
                        },
                    }}
                    variant="persistent"
                    anchor="left"
                    open={open}
                >
                    <DrawerHeader
                        sx={{
                            position: 'relative',
                            justifyContent: 'center',
                            minHeight: 80,
                            py: 1.5,
                            px: 2,
                        }}
                    >
                        <Box
                            component="img"
                            src="/images/hedgeiot_logo.svg"
                            alt="HedgeIoT"
                            sx={{ width: 140, height: 'auto', display: 'block', objectFit: 'contain', mx: 'auto' }}
                        />
                        <IconButton
                            onClick={handleDrawerClose}
                            size="small"
                            sx={{
                                position: 'absolute',
                                right: 10,
                                color: 'text.secondary',
                                bgcolor: alpha(theme.palette.primary.main, 0.08),
                                '&:hover': {
                                    bgcolor: alpha(theme.palette.primary.main, 0.16),
                                    color: theme.palette.primary.main,
                                },
                            }}
                        >
                            {theme.direction === 'ltr' ? <ChevronLeftIcon fontSize="small" /> : <ChevronRightIcon fontSize="small" />}
                        </IconButton>
                    </DrawerHeader>

                    <List sx={{ px: 1.5, pt: 1, pb: 0, flex: 1 }}>
                        {navItems.map((menuItem) => {
                            const active = isActive(menuItem.path);
                            return (
                                <ListItem
                                    key={menuItem.title}
                                    disablePadding
                                    sx={{ mb: 0.75 }}
                                >
                                    <ListItemButton
                                        onClick={() => {
                                            if (menuItem.onClick) {
                                                menuItem.onClick();
                                            } else if (menuItem.path) {
                                                navigate(menuItem.path);
                                            }
                                        }}
                                        sx={{
                                            borderRadius: 2,
                                            py: 1.4,
                                            px: 1.5,
                                            transition: 'background-color 0.2s ease',
                                            backgroundColor: active
                                                ? alpha(theme.palette.primary.main, 0.12)
                                                : 'transparent',
                                            '&:hover': {
                                                backgroundColor: active
                                                    ? alpha(theme.palette.primary.main, 0.16)
                                                    : alpha(theme.palette.primary.main, 0.06),
                                            },
                                        }}
                                    >
                                        <ListItemIcon sx={{ minWidth: 52 }}>
                                            <Box
                                                sx={{
                                                    width: 42,
                                                    height: 42,
                                                    borderRadius: 1.75,
                                                    display: 'flex',
                                                    alignItems: 'center',
                                                    justifyContent: 'center',
                                                    backgroundColor: active
                                                        ? theme.palette.primary.main
                                                        : alpha(theme.palette.primary.main, 0.1),
                                                    color: active ? '#fff' : theme.palette.primary.main,
                                                    transition: 'background-color 0.2s ease, color 0.2s ease',
                                                    '& .MuiSvgIcon-root': {
                                                        fontSize: 22,
                                                        color: 'inherit',
                                                    },
                                                }}
                                            >
                                                {menuItem.icon}
                                            </Box>
                                        </ListItemIcon>
                                        <ListItemText
                                            primary={
                                                <Typography
                                                    fontWeight={active ? 600 : 500}
                                                    fontSize={16}
                                                    align="left"
                                                    color={active ? theme.palette.primary.dark || '#1f8a5a' : 'text.primary'}
                                                    sx={{ letterSpacing: '-0.01em' }}
                                                >
                                                    {menuItem.title}
                                                </Typography>
                                            }
                                        />
                                    </ListItemButton>
                                </ListItem>
                            );
                        })}
                    </List>

                    <Box sx={{ mt: 'auto', px: 2, py: 2 }}>
                        <Divider sx={{ mb: 2, borderColor: alpha(theme.palette.primary.main, 0.12) }} />
                        <Typography
                            variant="caption"
                            sx={{ color: 'text.secondary', display: 'block', textAlign: 'center' }}
                        >
                            HedgeIoT Aggregator
                        </Typography>
                    </Box>
                </Drawer>

                <Main open={open} sx={{ background: '#F6F7F9' }}>
                    <DrawerHeader />
                    <Box
                        sx={{
                            width: '100%',
                            maxWidth: 1536, // MUI xl — normal screens
                            mx: 'auto',
                            px: { xs: 2, sm: 3 },
                            boxSizing: 'border-box',
                            // Wide / ultrawide: fill ~80% instead of staying capped at 1536
                            '@media (min-width: 1920px)': {
                                maxWidth: 'none',
                                width: '80%',
                            },
                        }}
                    >
                        {children}
                    </Box>
                </Main>
            </Box>

            <Footer open={open} sx={{ position: 'sticky', mt: 'auto' }}>
                <FooterContent />
            </Footer>
        </>
    );
}
