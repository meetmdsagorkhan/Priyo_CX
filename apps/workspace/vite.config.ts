import {defineConfig} from 'vite'
import react from '@vitejs/plugin-react'
export default defineConfig({plugins:[react()],base:'/priyo/workspace/',server:{port:5173,strictPort:true,proxy:{'/help':'http://127.0.0.1:8111','/ws':{target:'ws://127.0.0.1:8111',ws:true},'^/priyo/(cx|license)':{target:'http://127.0.0.1:8100',rewrite:p=>p.replace(/^\/priyo/,'')}}},build:{outDir:'dist',assetsInlineLimit:(file:string)=>/\.(woff2?|ttf|otf)$/.test(file)?false:undefined,rollupOptions:{input:{workspace:'index.html',widget:'widget.html'}}}})
