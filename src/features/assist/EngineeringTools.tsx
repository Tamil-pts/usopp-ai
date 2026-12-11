import {useState} from 'react';
import {FileSearch,Radio} from 'lucide-react';
import {LogDecoder} from './LogDecoderPanel';
import {Rs485LogDecoder} from './Rs485LogDecoder';
import './engineering-tools.css';

type View='menu'|'log'|'rs485';

export default function EngineeringTools() {
 const [view,setView]=useState<View>('menu');
 if(view==='log')return <LogDecoder onClose={()=>setView('menu')}/>;
 if(view==='rs485')return <Rs485LogDecoder onClose={()=>setView('menu')}/>;
 return <div className="engineeringTools">
  <div className="engineeringToolsGrid">
   <button type="button" className="engineeringToolCard" onClick={()=>setView('log')}>
    <FileSearch size={28}/>
    <h3>Log decoder</h3>
    <p>Decode recorded PLC captures from a B&R socket (SpinConnect) or a YBS socket (Embedded C) connection. Protocol is detected per frame; attach the matching metadata to map bytes to parameter names and values.</p>
   </button>
   <button type="button" className="engineeringToolCard" onClick={()=>setView('rs485')}>
    <Radio size={28}/>
    <h3>Log Decoder 2 (RS-485)</h3>
    <p>Decode a Docklight RS-485 capture of the RAP shift packet (GC 90, 56 bytes).</p>
   </button>
  </div>
 </div>;
}
