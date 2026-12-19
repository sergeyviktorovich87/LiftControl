import React from 'react';
import {House} from 'lucide-react';

export default function HomeNavigationButton({onHome,compact=false,disabled=false}) {
 return <button type="button" className={'page-back-button topbar-home'+(compact?' messenger-home':'')} onClick={onHome} disabled={disabled} aria-label="Домой" title="Домой"><House size={20} aria-hidden="true"/></button>;
}
