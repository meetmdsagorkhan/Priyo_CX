import {useRef,useState} from 'react'
import {Download,FileUp,Upload,X} from 'lucide-react'
import {api} from './types'
import {exportFileName} from './customerDirectory'

type InvalidRow={row_number:number;errors:string[]}
type ImportPreview={batch_id:string;confirmed:boolean;total_rows:number;valid_rows:number;invalid_rows:InvalidRow[];note?:string}
type ImportResult=ImportPreview&{created:{row_number:number;email:string;customer_id:number;duplicate:boolean}[];skipped_existing:{row_number:number;email:string;reason:string}[];failed:{row_number:number;email:string;errors:string[]}[]}

/** Customer import / export — the data-admin surface (Zoho puts
 * this under Setup > Data Administration, not on the list itself).
 * Import is two steps on purpose: preview validates every row
 * without writing anything; confirm creates only the valid rows,
 * skips emails already in the directory, and reports each row's
 * outcome. Export is a plain CSV of the directory fields only —
 * never notes, consent or internal flags.
 */
export default function CustomerDataAdmin({canCreate}:{canCreate:boolean}){
 const fileRef=useRef<HTMLInputElement>(null)
 const [file,setFile]=useState<File|null>(null)
 const [preview,setPreview]=useState<ImportPreview|null>(null)
 const [result,setResult]=useState<ImportResult|null>(null)
 const [busy,setBusy]=useState(false)
 const [error,setError]=useState('')
 const [notice,setNotice]=useState('')

 async function downloadExport(){
  setBusy(true);setError('');setNotice('')
  try{
   const response=await fetch('/priyo/cx/desk/customer-directory/export',{credentials:'same-origin',headers:{'X-Priyo-Request':'1'}})
   if(!response.ok){
    let message='The export could not be prepared.'
    try{const data=await response.json();if(typeof data?.detail==='string')message=data.detail}catch{/* keep default */}
    throw new Error(message)
   }
   const blob=await response.blob()
   const url=URL.createObjectURL(blob)
   const anchor=document.createElement('a')
   anchor.href=url;anchor.download=exportFileName();anchor.click()
   URL.revokeObjectURL(url)
   setNotice('Customer directory exported as CSV.')
  }catch(e){setError((e as Error).message)}
  finally{setBusy(false)}
 }

 async function submitImport(confirm:boolean){
  if(!file||busy)return
  setBusy(true);setError('');setNotice('')
  try{
   const csv=await file.text()
   const data=await api<ImportPreview|ImportResult>(`/desk/customer-directory/import?confirm=${confirm}`,'POST',{filename:file.name,csv})
   if(confirm){
    setResult(data as ImportResult);setPreview(null)
    setNotice('Import finished — see the per-row results below.')
   }else{
    setPreview(data as ImportPreview);setResult(null)
   }
  }catch(e){setError((e as Error).message)}
  finally{setBusy(false)}
 }

 return <section className="cx-data-admin" aria-label="Customer data administration">
  <header><div><h2>Customer data</h2><p>Import a customer list or export the directory. Imports are previewed before anything is created.</p></div>
   <button type="button" className="desk-secondary" disabled={busy||!canCreate} onClick={()=>void downloadExport()}><Download size={15}/> {busy?'Working…':'Export directory (CSV)'}</button>
  </header>
  {!canCreate&&<p className="composer-channel-note" role="status">Read-only department access: import and export need a writable support department.</p>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {notice&&<p className="library-visibility" role="status">{notice}</p>}
  <form onSubmit={e=>{e.preventDefault();void submitImport(false)}} aria-label="Import customers from CSV">
   <label className="cx-file-dropzone" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();const f=e.dataTransfer.files?.[0];if(f&&canCreate&&!busy){setFile(f);setPreview(null);setResult(null);setError('')}}}>
    <FileUp size={22} aria-hidden="true"/>
    <strong>{file?file.name:'Drop a CSV file here, or choose one'}</strong>
    <span>Columns firstname, lastname, email, phone · UTF-8, at most 100 customers, 512 KB maximum. Only firstname and email are required.</span>
    <input ref={fileRef} type="file" accept=".csv,text/csv" aria-label="Choose a customer CSV file" disabled={!canCreate||busy} onChange={e=>{setFile(e.target.files?.[0]||null);setPreview(null);setResult(null);setError('')}}/>
   </label>
   {file&&<p className="cx-file-name"><span>{file.name} · {Math.max(1,Math.round(file.size/1024))} KB</span><button type="button" className="desk-secondary" disabled={busy} onClick={()=>{setFile(null);setPreview(null);if(fileRef.current)fileRef.current.value=''}}><X size={14}/> Remove file</button></p>}
   <div className="cx-data-admin-actions">
    <button type="submit" className="desk-secondary" disabled={!canCreate||!file||busy}><Upload size={15}/> Preview import</button>
    {preview&&preview.valid_rows>0&&<button type="button" className="desk-primary" disabled={busy} onClick={()=>void submitImport(true)}>{busy?'Importing…':`Import ${preview.valid_rows} customer${preview.valid_rows===1?'':'s'}`}</button>}
   </div>
  </form>
  {preview&&<div className="cx-import-preview" role="status">
   <p><strong>{preview.valid_rows}</strong> of {preview.total_rows} rows are ready to import{preview.invalid_rows.length>0&&<span> · <strong>{preview.invalid_rows.length}</strong> row{preview.invalid_rows.length===1?'':'s'} need{preview.invalid_rows.length===1?'s':''} fixing</span>}.</p>
   {preview.invalid_rows.length>0&&<ul>{preview.invalid_rows.map(row=><li key={row.row_number}>Row {row.row_number}: {row.errors.join(' ')}</li>)}</ul>}
   {preview.note&&<p className="cx-stat-note">{preview.note}</p>}
  </div>}
  {result&&<div className="cx-import-result" role="status">
   <p><strong>{result.created.length}</strong> created · <strong>{result.skipped_existing.length}</strong> already in the directory · <strong>{result.failed.length}</strong> failed · <strong>{result.invalid_rows.length}</strong> invalid rows.</p>
   {result.skipped_existing.length>0&&<ul>{result.skipped_existing.map(row=><li key={row.row_number}>Row {row.row_number} ({row.email}): {row.reason}</li>)}</ul>}
   {result.failed.length>0&&<ul>{result.failed.map(row=><li key={row.row_number}>Row {row.row_number} ({row.email}): {row.errors.join(' ')}</li>)}</ul>}
   {result.invalid_rows.length>0&&<ul>{result.invalid_rows.map(row=><li key={row.row_number}>Row {row.row_number}: {row.errors.join(' ')}</li>)}</ul>}
  </div>}
 </section>
}
