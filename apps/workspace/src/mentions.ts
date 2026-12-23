// Pure helper for @mentions (tested in tests/snooze.test.mjs).
export type Mention={id:number;name:string}

// Only colleagues whose "@Name" is still in the note are told; at most 10, each once.
export function mentionedIds(body:string,mentions:Mention[]):number[]{
 return [...new Set(mentions.filter(m=>body.includes('@'+m.name)).map(m=>m.id))].slice(0,10)
}
