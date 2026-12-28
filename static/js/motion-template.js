/* Motion Template — choreography only; no business logic or network calls. */
(() => {
"use strict";
const reduce=window.matchMedia("(prefers-reduced-motion: reduce)");
const tabs=[...document.querySelectorAll(".nav-tab")],panels=[...document.querySelectorAll(".tab-panel")];
const selector=".billing-product-card, #product-list tr, #sales-history-list tr, .cart-item";
if(reduce.matches)return;
const animate=(el,frames,opts={})=>{if(el&&typeof el.animate==="function"&&!reduce.matches)el.animate(frames,{duration:620,easing:"cubic-bezier(.16,1,.3,1)",fill:"both",...opts})};
function enterPanel(panel){
 if(!panel||panel.hidden)return;
 animate(panel,[{opacity:0,transform:"translate3d(0,18px,0) scale(.994)",filter:"blur(3px)"},{opacity:1,transform:"none",filter:"blur(0)"}],{duration:680});
 const title=panel.querySelector(".page-heading h1");
 animate(title,[{opacity:0,transform:"translate3d(0,12px,0)"},{opacity:1,transform:"none"}],{duration:760,delay:90});
 panel.querySelectorAll(".dashboard-card,.inventory-section,.billing-products,.billing-cart,.sales-history-section").forEach((el,i)=>animate(el,[{opacity:0,transform:"translate3d(0,16px,0) scale(.99)"},{opacity:1,transform:"none"}],{duration:560,delay:100+Math.min(i,5)*65}));
}
function animateRows(root){
 if(!root||reduce.matches)return;
 const rows=root.matches?.(selector)?[root]:[...root.querySelectorAll(selector)];
 rows.slice(0,12).forEach((row,i)=>animate(row,[{opacity:0,transform:"translate3d(0,10px,0) scale(.992)"},{opacity:1,transform:"none"}],{duration:430,delay:Math.min(i,8)*34}));
}
tabs.forEach(tab=>tab.addEventListener("click",()=>requestAnimationFrame(()=>enterPanel(document.getElementById(tab.getAttribute("aria-controls"))))));
const observer=new MutationObserver(records=>records.forEach(record=>{
 if(record.type==="attributes"&&record.attributeName==="hidden"&&!record.target.hidden)enterPanel(record.target);
 record.addedNodes.forEach(node=>{if(node instanceof HTMLElement)animateRows(node)});
}));
panels.forEach(panel=>observer.observe(panel,{attributes:true,attributeFilter:["hidden"],childList:true,subtree:true}));
document.addEventListener("click",event=>{
 const button=event.target instanceof Element?event.target.closest("button"):null;
 if(!button||button.disabled||button.closest(".main-navigation"))return;
 animate(button,[{transform:"scale(1)"},{transform:"scale(.965)",offset:.42},{transform:"scale(1)"}],{duration:250,easing:"cubic-bezier(.2,.8,.2,1)"});
});
const checkout=document.getElementById("finalize-bill-btn");
if(checkout){const progress=new MutationObserver(()=>checkout.classList.toggle("motion-template-processing",checkout.textContent.trim()==="Processing..."));progress.observe(checkout,{childList:true,characterData:true,subtree:true})}
document.querySelectorAll(".dashboard-card,.billing-product-card").forEach(card=>{
 card.addEventListener("pointermove",event=>{
  if(event.pointerType!=="mouse")return;
  const rect=card.getBoundingClientRect(),x=(event.clientX-rect.left)/rect.width-.5,y=(event.clientY-rect.top)/rect.height-.5;
  card.style.setProperty("--mt-pointer-x",(x*8)+"px");card.style.setProperty("--mt-pointer-y",(y*-6)+"px");
 });
 card.addEventListener("pointerleave",()=>{card.style.removeProperty("--mt-pointer-x");card.style.removeProperty("--mt-pointer-y")});
});
enterPanel(panels.find(panel=>!panel.hidden));animateRows(document);
reduce.addEventListener?.("change",event=>{if(event.matches)observer.disconnect()});
})();