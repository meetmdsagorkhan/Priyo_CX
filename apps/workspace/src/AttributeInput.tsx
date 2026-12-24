import {isoToWallInput,wallInputToIso} from './datetime'
// Round 2.6 — one input for a custom attribute, by its type (used on tickets and in macros).
export type Attribute={id:string;label:string;field_type:string;required:boolean;options:string[];value?:unknown;editable:boolean;why_not:string}

const NUMBER_TYPES=new Set(['integer','number','decimal','percent','currency'])

/** What the input shows for a stored value. */
export function attributeText(a:Pick<Attribute,'field_type'>,value:unknown):string{
 if(value===null||value===undefined)return ''
 if(Array.isArray(value))return value.join(', ')
 if(typeof value==='boolean')return value?'Yes':'No'
 if(a.field_type==='datetime'&&typeof value==='string')return isoToWallInput(value)||value.slice(0,16)
 return String(value)
}

/** The value to send for what was typed ('' clears it; a date-time is wall time in the display timezone). */
export function attributeValue(a:Pick<Attribute,'field_type'>,text:string):unknown{
 if(text.trim()==='')return null
 if(a.field_type==='datetime')return wallInputToIso(text)??text
 return text
}

export default function AttributeInput({attribute,value,disabled,onChange,id}:{attribute:Attribute;value:unknown;disabled?:boolean;onChange:(v:unknown)=>void;id?:string}){
 const a=attribute
 const off=disabled||!a.editable
 const label=a.label+(a.required?' (required)':'')
 if(a.field_type==='checkbox')return<label className="attr-check"><input id={id} type="checkbox" disabled={off} checked={value===true} onChange={e=>onChange(e.target.checked)}/>{label}</label>
 if(a.field_type==='dropdown'||a.field_type==='coloured_picklist')return<label>{label}<select id={id} disabled={off} value={typeof value==='string'?value:''} onChange={e=>onChange(e.target.value||null)}><option value="">—</option>{a.options.map(o=><option key={o} value={o}>{o}</option>)}</select></label>
 if(a.field_type==='multiselect'||a.field_type==='coloured_multiselect'){
  const chosen=Array.isArray(value)?value as string[]:[]
  return<fieldset className="attr-multi" disabled={off}><legend>{label}</legend>{a.options.map(o=><label key={o}><input type="checkbox" checked={chosen.includes(o)} onChange={e=>{const next=e.target.checked?[...chosen,o]:chosen.filter(x=>x!==o);onChange(next.length?a.options.filter(x=>next.includes(x)):null)}}/>{o}</label>)}</fieldset>
 }
 if(a.field_type==='textarea')return<label>{label}<textarea id={id} rows={3} disabled={off} maxLength={5000} value={attributeText(a,value)} onChange={e=>onChange(e.target.value===''?null:e.target.value)}/></label>
 const type=a.field_type==='date'?'date':a.field_type==='datetime'?'datetime-local':a.field_type==='email'?'email':a.field_type==='url'?'url':a.field_type==='phone'?'tel':NUMBER_TYPES.has(a.field_type)?'number':'text'
 const step=a.field_type==='integer'||a.field_type==='number'?'1':NUMBER_TYPES.has(a.field_type)?'any':undefined
 return<label>{label}<input id={id} type={type} step={step} disabled={off} title={a.why_not||undefined} value={attributeText(a,value)} onChange={e=>onChange(attributeValue(a,e.target.value))}/>{!a.editable&&a.why_not?<small>{a.why_not}</small>:null}</label>
}
