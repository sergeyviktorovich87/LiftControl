// Adapt all existing screen typography and spacing without changing layout widths,
// breakpoints, status colours, or print documents. Relative em sizes inherit scale.
export default function appearanceCss(){return {postcssPlugin:'workspace-appearance',Declaration(decl){
 for(let node=decl.parent;node;node=node.parent)if(node.type==='atrule'&&(node.name==='font-face'||node.name==='media'&&node.params?.includes('print')))return;
 const size=decl.prop==='font-size'||decl.prop==='font';
 const spacing=/^(padding(?:-(?:top|right|bottom|left|inline|block)(?:-start|-end)?)?|gap|row-gap|column-gap)$/.test(decl.prop);
 if(!size&&!spacing)return;
 const variable=size?'--ui-font-scale':'--ui-density';if(decl.value.includes(variable))return;
 if(decl.prop==='font-size'&&decl.value.replace(/\s/g,'')==='max(16px,1em)'){decl.value='max(16px, calc(16px * var(--ui-font-scale, 1)), 1em)';return;}
 decl.value=decl.value.replace(/(?<![\w#-])(-?(?:\d*\.)?\d+)(px|rem|vw|vh)\b/g,(_,n,unit)=>`calc(${n}${unit} * var(${variable}, 1))`);
}};}
