// Only called after the existing Studio owner pairing check.
const PART = 8 * 1024 * 1024;
const hex = /^[a-f0-9]{64}$/;
const media = /\.(mov|mp4|m4v|jpe?g|png|heic|heif|webp)$/i;
const digest = async bytes => Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), x => x.toString(16).padStart(2,"0")).join("");

export async function receiveUpload(req, env, respond) {
  const url = new URL(req.url);
  if (req.method !== "POST" || req.headers.get("Origin") !== url.origin) return respond({},403);
  const length = Number(req.headers.get("Content-Length"));
  if (!Number.isSafeInteger(length) || length < 1) return respond({error:"Request length required"},411);
  const part = url.pathname.match(/^\/day\/studio\/upload\/part\/([a-f0-9]{64})$/);
  if (part) {
    if (length > PART || req.headers.get("Content-Type") !== "application/octet-stream") return respond({},400);
    const bytes = await req.arrayBuffer();
    if (bytes.byteLength !== length || await digest(bytes) !== part[1]) return respond({error:"File chunk changed"},400);
    await env.STATE.put("studio:upload-part:"+part[1],bytes);
    return respond({received:true});
  }
  if (url.pathname !== "/day/studio/upload/batch") return respond({},404);
  if (length > 256000 || req.headers.get("Content-Type") !== "application/json") return respond({},400);
  const body = await req.json();
  const note = typeof body.note === "string" && body.note.trim();
  const files = body.files;
  if (!note || note.length > 2000 || !Array.isArray(files) || !files.length || files.length > 100) return respond({error:"Select files and dictate one batch note."},400);
  for (const f of files) {
    if (!f || typeof f.name !== "string" || f.name.length > 255 || /[\\/\x00-\x1f]/.test(f.name) || !media.test(f.name)
      || !Number.isSafeInteger(f.size) || f.size < 1 || f.size > 4*1024**3 || !Array.isArray(f.parts)
      || f.parts.length !== Math.ceil(f.size/PART) || !f.parts.every(h=>typeof h==="string" && hex.test(h))) return respond({error:"Unsupported or incomplete media"},400);
  }
  const record = {version:1,note,files:files.map(({name,size,parts})=>({name,size,parts}))};
  const raw = JSON.stringify(record);
  const id = await digest(new TextEncoder().encode(raw));
  await env.STATE.put("studio:phone-upload:"+id,raw);
  return respond({id,count:files.length,received:true});
}

// Inlined by the authenticated HTML page so uploads stay on its existing origin.
export function phonePicker() {
  const picker=document.getElementById("phoneFiles"), send=document.getElementById("uploadBatch");
  const note=document.getElementById("uploadNote"), status=document.getElementById("uploadStatus");
  let busy=false;
  let recording=false;
  const dictate=document.getElementById("dictateBatch"), Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
  function state(){send.disabled=busy || recording || !picker.files.length || !note.value.trim();picker.disabled=busy;note.disabled=busy;dictate.disabled=busy;}
  let recognition=null;
  dictate.onclick=()=>{
    if(!Speech){note.focus();status.textContent="Use the microphone on your iPhone keyboard to dictate.";return;}
    if(recording){recognition.stop();return;}
    recognition=new Speech();
    recognition.lang=document.documentElement.lang||navigator.language;
    recognition.onresult=e=>{const words=e.results[0][0].transcript.trim();if(words)note.value=(note.value.trim()+" "+words).trim().slice(0,2000);state();};
    recognition.onend=()=>{recording=false;dictate.textContent="Dictate batch note";state();};
    recognition.onerror=()=>{note.focus();status.textContent="Use the keyboard microphone if speech recognition is unavailable.";};
    try{recognition.start();recording=true;dictate.textContent="Finish dictation";state();}catch{recognition.onerror();}
  };
  picker.onchange=()=>{status.textContent=picker.files.length+" selected";state();};
  note.oninput=state;
  send.onclick=async()=>{
    const selected=Array.from(picker.files), context=note.value.trim();
    if(busy || !selected.length || !context)return;
    if(selected.length>100 || selected.some(f=>!f.size || f.size>4*1024**3 || !/\.(mov|mp4|m4v|jpe?g|png|heic|heif|webp)$/i.test(f.name))){
      status.textContent="Choose up to 100 supported photos or videos, up to 4 GB each.";return;
    }
    busy=true;state();
    async function post(path,type,body){
      const r=await fetch("/day/studio/upload/"+path,{method:"POST",headers:{"Content-Type":type},body});
      if(!r.ok)throw Error("Upload failed ("+r.status+"). Your selection and note are still here.");
      return r.json();
    }
    try{
      const files=[], chunk=8*1024*1024;
      for(const [index,f] of selected.entries()){
        const parts=[];
        for(let start=0;start<f.size;start+=chunk){
          status.textContent="Uploading "+(index+1)+" of "+selected.length+" · "+f.name+" · "+Math.floor(start/f.size*100)+"%";
          const bytes=await f.slice(start,start+chunk).arrayBuffer();
          const h=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),x=>x.toString(16).padStart(2,"0")).join("");
          await post("part/"+h,"application/octet-stream",bytes);parts.push(h);
        }
        files.push({name:f.name,size:f.size,parts});
      }
      const saved=await post("batch","application/json",JSON.stringify({note:context,files}));
      status.textContent="Received "+saved.count+" files and your note. Studio batch "+saved.id.slice(0,12)+".";
      picker.value="";note.value="";
    }catch(e){status.textContent=e.message;}finally{busy=false;state();}
  };
  state();
}
