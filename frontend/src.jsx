import React,{useEffect,useState} from 'react';import{createRoot}from'react-dom/client';import'./style.css';
function App(){const [products,setProducts]=useState([]),[cats,setCats]=useState([]),[q,setQ]=useState('');useEffect(()=>{fetch((import.meta.env.VITE_API_URL||'http://localhost:8000')+'/api/products/').then(r=>r.json()).then(d=>setProducts(d.results||d)).catch(()=>{});fetch((import.meta.env.VITE_API_URL||'http://localhost:8000')+'/api/categories/').then(r=>r.json()).then(d=>setCats(d.results||d)).catch(()=>{});},[]);return <>
<header>
  <div className="header-brand">
    <button className="menu-btn" aria-label="منو">☰</button>
    <div className="brand">پوزکالا</div>
  </div>
  <input value={q} onChange={e=>setQ(e.target.value)} placeholder="جستجوی محصولات"/>
  <button onClick={()=>{}}>جستجو</button>
</header>
<nav>{cats.map(c=><span key={c.id}>{c.name}</span>)}</nav><section className="hero"><h1>انتخابی هوشمند، خریدی ساده</h1><p>به فروشگاه پوزکالا خوش آمدید</p></section><h2>محصولات</h2><section className="grid">{products.filter(p=>p.name.includes(q)).map(p=><article key={p.id}><img src={p.image_url||'https://placehold.co/600x400?text=Pozkala'} alt={p.name}/><h3>{p.name}</h3><p>{p.price.toLocaleString('fa-IR')} تومان</p><small>موجودی: {p.stock}</small></article>)}</section><footer>پوزکالا · تماس 09935993018 · <a href="https://binom.ir/u/kafinet1/">شبکه‌های اجتماعی</a></footer></>}
createRoot(document.getElementById('root')).render(<App/>);
