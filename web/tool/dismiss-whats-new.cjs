const {version}=require('../package.json');
const notes=require('../src/releaseNotes.json');

async function dismissWhatsNew(page){
 if(!notes[version]?.length)return;
 const dialog=page.getByRole('dialog',{name:'Что нового',exact:true});
 await dialog.getByRole('button',{name:'Понятно',exact:true}).click();
 await dialog.waitFor({state:'hidden'});
}
module.exports={dismissWhatsNew};
