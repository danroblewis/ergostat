function w(){return typeof SharedArrayBuffer<"u"&&typeof navigator<"u"&&!!navigator.hardwareConcurrency}function y(o){return async function*(n,d=1,l=[]){const a=[];let f=()=>{},i;for(o(n,d,l,s=>{a.push(s),f()}).then(s=>{i=s,f()});i===void 0||a.length>0;)a.length>0?yield a.shift():await new Promise(s=>f=s);return i}}function h(o){let e,n,d=Promise.resolve();function l(t){n?.resolve({Result:"ERROR",Error:String(t)}),n=void 0}function a(){if(!e){const t=e=o();t.onReply(r=>{e===t&&(r.type==="model"?n?.onModel?.(r.model):(n?.resolve(r.result),n=void 0))}),t.onError(r=>{e===t&&(e=void 0,l(r),t.terminate())})}return e}function f(t,r){return new Promise(u=>{n={resolve:u,onModel:r};try{const c=a();c.ref?.(),c.postMessage(t)}catch(c){l(c)}}).finally(()=>e?.unref?.())}function i(t,r){const u=d.then(()=>f(t,r));return d=u.catch(()=>{}),u}async function s(...t){const[r,u,c,p]=t;return await i({type:"run",args:[r,u,c],stream:!!p},p)}async function m(t){const r=await i({type:"init",wasmUrl:t});if(r?.Result==="ERROR")throw new Error(r.Error)}async function g(t){if(e){const r=e.terminate();e=void 0,l("Aborted by restart()."),await r}t!==void 0&&await m(t)}return{run:s,init:m,restart:g,stream:y(s)}}function R(){if(new URL(import.meta.url).origin===location.origin)return new Worker(new URL("/static/app/assets/run.worker-boZhCzpk.js",import.meta.url),{type:"module"});const o=new URL("data:text/javascript;base64,aW1wb3J0IHsgc2VydmUgfSBmcm9tICIuL3dvcmtlci5qcyI7CmNvbnN0IHBvc3QgPSBwb3N0TWVzc2FnZTsKY29uc3QgaGFuZGxlID0gc2VydmUocG9zdCk7Cm9ubWVzc2FnZSA9IChldmVudCkgPT4gaGFuZGxlKGV2ZW50LmRhdGEpOwo=",import.meta.url),e=`
    const queued = [];
    self.onmessage = (event) => queued.push(event);
    try {
      await import(${JSON.stringify(o.href)});
    } catch (error) {
      self.onmessage = () =>
        self.postMessage({
          type: "result",
          result: { Result: "ERROR", Error: String(error) },
        });
    }
    queued.forEach((event) => self.onmessage(event));
  `,n=new Blob([e],{type:"text/javascript"});return new Worker(URL.createObjectURL(n),{type:"module"})}const{run:v,init:b,restart:k,stream:E}=h(()=>{const o=R();return{postMessage:e=>o.postMessage(e),onReply:e=>o.onmessage=n=>e(n.data),onError:e=>o.addEventListener("error",n=>e(n.message||n)),terminate:()=>o.terminate()}});var C={run:v,init:b,restart:k,stream:E,supportsThreads:w};export{C as default,b as init,k as restart,v as run,E as stream,w as supportsThreads};
