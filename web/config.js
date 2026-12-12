const cfg={brand:'CareBridge Africa',accent:'#754033',glow:'#ffbe88',label:'FAMILY SERVICES   /   NIGERIA',title:'Family coordination',sub:'Manage consent, membership and appointments. Check your billing status before scheduling.',list:'Families & network',report:'Service history',top:['new','provider'],forms:{
new:['+ Enroll family','name|Beneficiary alias','sponsor|Sponsor alias','city|City|Lagos/Abuja/Port Harcourt','plan|Coordination tier|Essential/Standard/Premium/Gold/Platinum/Concierge/PremiumQuarterly/PremiumHalfYear/PremiumAnnual'],
provider:['Add provider','name|Provider name','city|City|Lagos/Abuja/Port Harcourt'],verify:['Verify provider','proof|Registration and agreement reference'],consent:['Record consent','proof|Beneficiary consent reference'],settle:['Simulate payment','ref|Unique receipt reference'],request:['Request visit','service|Service|Visit coordination/Lab appointment/Pharmacy pickup'],confirm:['Confirm appointment','date|Visit date|date','confirmation|Provider booking reference'],complete:['Verify completion','receipt|Service reference'],cancel:['Withdraw & stop','reason|Reason'],refund:['Simulate reversal','ref|Reversal receipt']}}

cfg.top.push('connector');cfg.forms.connector=['Find slots','source|Verified FHIR schedule ID for selected booking']
Object.assign(cfg.forms,{
 vet:['Record vetting','display|Caregiver public display name','job|Role or qualification','identity|Identity verification reference','screen|Completed background screening reference','refs|Checked references record','credential|Credential verification record','expires|Earliest evidence expiry or annual review|date','attest|All four checks completed and passed|Passed/'],
 suspend:['Suspend caregiver','reason|Reason for suspension'],
 reassign:['Assign replacement','confirm|Use current vetted caregiver|Confirm/'],
 share:['Share with sponsor','sponsor|Type the assigned sponsor alias','until|Share through this date (90 days maximum)|date','allow|Allow this sponsor to see visit dates, status updates, caregiver review and new check-ins|Allow/'],
 unshare:['Stop sharing','confirm|Stop live updates without cancelling membership|Stop/'],
 pulse:['Family check-in','update|Select an update|Checked in/Please call me/Request coordinator follow-up'],
 progress:['Visit update','stage|Caregiver-reported status|On the way/Arrived/Visit underway/Visit ended/Unable to reach family']
})
