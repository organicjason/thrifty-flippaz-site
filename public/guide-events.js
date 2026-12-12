const guide=document.querySelector("[data-guide-slug]");
if(guide && !navigator.globalPrivacyControl && navigator.doNotTrack!=="1"){
  const emit=type=>{
    const body=new URLSearchParams({slug:guide.dataset.guideSlug,type,matched:guide.dataset.shopMatch});
    navigator.sendBeacon?.("/api/guide-event",body);
  };
  emit("view");
  document.addEventListener("click",e=>{
    const a=e.target.closest?.("a");
    if(a?.closest('[aria-label="From the shop"]') && a.getAttribute("href")?.startsWith("/shop/") && a.pathname!=="/shop/")emit("product");
    if(a?.closest(".offer-actions"))emit("seller_cta");
  });
}
