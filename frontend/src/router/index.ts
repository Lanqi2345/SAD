import { createRouter, createWebHistory } from 'vue-router'
import Home from '../views/Home.vue'

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: Home },
    { path: '/account', component: () => import('../views/Account.vue') },
    { path: '/discover', component: () => import('../views/Discover.vue') },
    { path: '/trips', component: () => import('../views/Trips.vue') },
    { path: '/trips/new', component: () => import('../views/NewTrip.vue') },
    { path: '/trips/:id', component: () => import('../views/SelectPlaces.vue') },
    { path: '/trips/:id/details', component: () => import('../views/TripDetails.vue') },
    { path: '/trips/:id/itinerary', component: () => import('../views/Planner.vue') },
    { path: '/admin', component: () => import('../views/Admin.vue') },
  ],
})
