EMOJIS = dict.fromkeys(['voice', 'logs', 'join', 'ticket', 'game', 'ticket_alt', 'gavel', 'staff', 'hand', 'x', 'question', 'handshake', 'tiktok', 'twitter', 'youtube', 'button'], '')
def q(text, options=None):
    return dict(text=text, options=options or [])
YES=['Yes','No']
def section(name,*questions): return dict(name=name,questions=list(questions))
def ticket(name,description,emoji,*sections): return dict(name=name,description=description,emoji=emoji,category='',roles=[],sections=list(sections))
TICKETS = {
'staff':ticket('Staff Application','Apply to join our staff team and help shape the community.','staff',
section('Section I | General Information',q('Please provide us your discord username and user ID.'),q('Please provide us with your exact age in years.'),q('Please provide us with your time zone in UTC format (UTC -/+ 0 - 12).'),q('How long have you been a member of the Xora Esports discord server?'),q('Do you have a working microphone or audio input device that can be used in staff meetings, calls, and miscellaneous?')),
section('Section II | Position & Availability',q('What level of authority are you looking to apply for?',['High Authority','Middle Authority','Low Authority']),q('From a realistic point of view, how many weekly hours could you work as a staff member for Xora Esports?'),q('What days are you most active on discord? What times?'),q('Are you currently a staff member for any other discord server or esports organization? If yes, please list your role/position and the name of the server/organization.')),
section('Section III | Experience & Skills',q('Please link a document containing your experience or a resume of yours.'),q('What are your strengths and weaknesses?')),
section('Section IV | Motivation & Structural',q('What can you do for Xora Esports as a staff members that other applicants cannot? Why should we choose you?'),q('Why did you choose Xora Esports as a choice of application? What are your motivations for wanting to join this team?'),q('Do you understand that Xora Esports retains the right to remove you from your position as staff at any time with valid reasons?',YES),q("Do you agree to follow all of Xora Esports's terms and policies?",YES))),
'fortnite':ticket('Fortnite Application','Apply for our competitive or content creation rosters.','game',section('Application',q('Please link your Fortnite tracker here.'),q('Please link a google drive containing 3 - 5 clips here.'),q('Please link your social media accounts or guns.lol here.'),q('Why do you want to join Xora Esports?'),q('Are you looking for a paid contract?',YES))),
'support':ticket('Support Ticket','Get confidential assistance from our staff.','question',section('Support',q('How may our staff assist you today?'),q('Is there anything else you would like our staff to know?'))),
'business':ticket('Business Inquiry','Discuss sponsorships, partnerships and business opportunities.','handshake',section('Business inquiry',q('Is this a sponsorship inquiry?',YES),q('What is your inquiry?'),q('Do you have any additional information you would like to provide us with?')))
}
AUDITS=['channel_create','channel_delete','channel_permissions','role_permissions','voice','member_join','member_leave','timeout','kick','ban','mute','warn','server_edit','category_create','category_delete','category_permissions','category_name','channel_name','role_name','nickname','user_roles','case_open','case_close','case_edit','server_lock','server_unlock','message_delete','message_edit','automod','security','role_create','role_delete']
def rule(action,minutes=0,threshold=1,window=0):
    return dict(enabled=True,action=action,minutes=minutes,threshold=threshold,window=window)
RULES={**{k:rule('strip') for k in ['channel_create','channel_delete','role_create','role_delete','server_edit','dangerous_permission','safety_edit']},'spam':rule('timeout',1,5,10),'invite':rule('timeout',60),'mass_kick':rule('strip',0,5,86400),'mass_ban':rule('strip',0,5,86400),'profanity':rule('timeout',60),'bot_add':rule('kick_both'),'nsfw':rule('timeout',1440)}
DEFAULT=dict(color='#e51d2a',tickets=TICKETS,ticket_log='',audit_log='',audit_routes={x:'' for x in AUDITS},high_roles=[],trusted_users=[],trusted_roles=[],security_live=False,rules=RULES,blocked_words=['motherfucker','motherfucking','cunt','fuck','fucking'],nsfw_enabled=False,welcome=dict(channel='',title='Welcome to Xora Esports',description='Welcome {mention}! We are glad to have you as part of Xora Esports.',enabled=True),social=[],panel_title='Xora Esports | Assistance',panel_description='Select the ticket that best fits your request. Our team will assist you as soon as possible.',guidelines="""**Respect the community**
Treat everyone with respect. Harassment, discrimination, threats, and hateful conduct are prohibited.
**Keep the server safe**
No spam, unsolicited advertising, malicious links, impersonation, explicit content or leaking personal information.
**Competitive integrity**
No cheating, account trading, exploits or dishonest claims about performance. Represent Xora Esports professionally.
**Use the right channels**
Keep conversations on topic and use tickets for private matters. Do not ping staff unnecessarily.
**Staff and enforcement**
Follow Discord's Terms of Service and Community Guidelines. Staff may take proportionate action; use a support ticket to appeal.
**Protect your privacy**
Never share passwords, tokens, home addresses or other sensitive personal information.""")

# v2: older databases gain only new keys; configured ticket rules stay intact.
DEFAULT['verification'] = dict(enabled=False, channel='', role='', unverified_role='', mode='one_click', minimum_age_days=0, title='Xora Esports | Verification', description='Verify your account to gain access to the Xora Esports community.', button='Verify')
DEFAULT['audit_routes']['verification']=''

DEFAULT['emoji_ids']=EMOJIS.copy()
DEFAULT['website_url']=''
DEFAULT['player_requirements']='## Competitive applicants\nProvide your current competitive profile, recent results and gameplay examples. Staff review eligibility and roster fit individually.\n## Content creators\nProvide social accounts and recent content examples. Maintain a professional presence.\n## Community standards\nRepresent Xora Esports respectfully and follow community guidelines. Final roster requirements are set by management.'
