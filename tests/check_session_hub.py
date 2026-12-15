import asyncio
from types import SimpleNamespace as NS
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from smoke_boot import FakeContext
from _env import isolate_data_dir
isolate_data_dir()
from astrbot_plugin_congling.main import ConglingPlugin
from astrbot_plugin_congling.core.session_hub import SessionHub

A='qq:GroupMessage:42'
B='qq:FriendMessage:42'
C='qq:GroupMessage:43'
from astrbot.api.message_components import Plain
class Event:
    async def send(self, message):
        if message.chain[0].text == 'unsent':
            raise IOError('simulated delivery failure')
        return True

    def __init__(self,u,wake=True):
        self.unified_msg_origin=u
        self.is_at_or_wake_command=wake
        self.blocked=False
    def get_group_id(self):return self.unified_msg_origin.split(':')[2] if 'GroupMessage' in self.unified_msg_origin else ''
    def get_sender_id(self):return '42'
    def get_platform_name(self):return 'aiocqhttp'
    def get_self_id(self):return '9'
    def should_call_llm(self,b):self.blocked=b
    def get_result(self):return NS(chain=[NS(text='outgoing')])

def msg(mid,text,actor='42'):return NS(msg_id=mid,text=text,sender_id=actor)
def request():return NS(extra_user_content_parts=[],system_prompt='')
async def run():
    web='webchat:FriendMessage:webchat!astrbot!id'
    default='default:FriendMessage:42'
    ctx=FakeContext()
    async def choices(**kw):return [NS(user_id=u,title=u) for u in [A,B,C,web,default]],5
    ctx.conversation_manager=NS(get_filtered_conversations=choices)
    plugin=ConglingPlugin(ctx,{})
    await plugin.initialize()
    directory=plugin.hub
    h=directory.hubs['default']
    try:
        assert not h.active(A)
        options=await h.choices()
        assert default in options and web not in options
        assert not h.eligible('WebChat:FriendMessage:123')
        assert not h.eligible('default:FriendMessage:webchat!astrbot!id')
        try:await h.configure(dict(enabled=True,members=[web],revision=0))
        except ValueError:pass
        else:raise AssertionError('WebChat selected')
        await h.db.kv_set(h.key,dict(enabled=True,members={web:'old',default:'ok'}))
        old=SessionHub(plugin);await old.start()
        assert old.active(default) and not old.active(web) and web not in old.members
        await h.configure(dict(enabled=True,members=[A,B],revision=0))
        assert not h.active(C) and h.active(A)
        h2=SessionHub(plugin);await h2.start();assert h2.uid==h.uid and h2.active(B)
        a=Event(A,False); b=Event(B); c=Event(C)
        await h.record(a,msg('1','group-question'));assert a.blocked
        await h.record(c,msg('2','outside'));assert not hasattr(c,'_cl_token')
        await h.record(Event(A),msg('1','group-question'))
        await h.record(Event(A),msg('3','other-person','88'))
        await h.record(b,msg('1','dm-secret'));assert not b.blocked
        assert await h.db.scalar('SELECT COUNT(*) FROM hub_events')==3
        r=request();native=[{'role':'user','content':'old-local'}]
        r.contexts=native;r.conversation=NS(history='old-local')
        await h.enter(b,r);await h.enter(b,r)
        assert r.contexts==[] and r.conversation is None and native[0]['content']=='old-local'
        untouched=request();untouched.contexts=native;await h.enter(c,untouched)
        assert untouched.contexts is native
        data=str(r.extra_user_content_parts)
        assert len(r.extra_user_content_parts)==1 and 'group-question' in data and 'other-person' in data and 'dm-secret' not in data,data
        a2=Event(A);await h.record(a2,msg('4','mention'));assert not a2.blocked
        pending=asyncio.create_task(h.enter(a2,request()));await asyncio.sleep(.02);assert h.waiting==1
        await b.send(NS(chain=[Plain(text='outgoing')]))
        try:
            await b.send(NS(chain=[Plain(text='unsent')]))
        except IOError:pass
        await h.sent(b);await asyncio.wait_for(pending,2)
        assert await h.db.scalar('SELECT body FROM hub_events WHERE own=1')=='outgoing'
        assert 'group-question' in await h.context(b)
        assert 'group-question' in await h2.context(b)
        await h.record(Event(A,False),msg('5','retry-me'))
        failed=Event(B);await h.record(failed,msg('6','failed-request'))
        await h.enter(failed,request());await h.sent(failed)
        assert 'retry-me' in await h.context(b)
        async def interrupted():
            await h.enter(failed,request())
            await asyncio.sleep(5)
        task=asyncio.create_task(interrupted());await asyncio.sleep(.05);task.cancel()
        await asyncio.gather(task,return_exceptions=True);await asyncio.sleep(0)
        assert not h.turn.locked()
        assert 'retry-me' in await h.context(b)
        cross=await h.context(a2)
        assert 'dm-secret' in cross and 'outgoing' in cross and 'unsent' not in cross and 'outside' not in cross
        await h.sent(a2);assert not h.turn.locked()
        assert not (await plugin.proactive.send_one({'umo':A,'session_id':'42'}))['ok']
        assert not (await plugin.proactive.send_external(B,'test'))['ok']
        await h.enter(a2,request())
        await h.configure(dict(enabled=True,members=[B],revision=1));assert not h.active(A)
        await h.sent(a2);assert not h.turn.locked()
        assert 'retry-me' not in await h.context(b)
        await h.configure(dict(enabled=True,members=[A,B],revision=2));assert 'group-question' not in await h.context(b)
        try:await h.configure(dict(enabled=True,members=[C],revision=0))
        except ValueError:pass
        else:raise AssertionError('accepted stale settings')
        import time
        peer='qq:FriendMessage:858018804'
        h.members[peer]='simulated'
        await h.db.execute("INSERT INTO msg_archive(umo,session_kind,session_id,sender_id,ts,text) VALUES(?,?,?,?,?,?)",(peer,'private','858018804','858018804',int(time.time())-4,'secret-third'))
        plugin.is_admin=lambda e: True
        ctx=await h.context(b)
        assert '已统合 3' in ctx and '8804' in ctx and 'secret-third' not in ctx,ctx
        group=Event(A);await h.record(group,msg('8','hello'))
        assert '8804' not in await h.context(group)
        plugin.is_admin=lambda e: False
        assert '8804' not in await h.context(b)
        empty=Event(B);await h.record(empty,msg('',''));assert not hasattr(empty,'_cl_token')
        await h.bootstrap(h.members)
        await h.bootstrap(h.members)
        assert await h.db.scalar('SELECT COUNT(*) FROM hub_events WHERE window=?',(peer,))==1
        assert 'secret-third' in await h.context(b)
        other=Event(peer);await h.record(other,msg('12','peer-live','858018804'))
        assert 'peer-live' in await h.context(b) and 'dm-secret' in await h.context(other)
        assert 'peer-live' in await h.context(group)
        sent=[]
        async def send(u,chain):sent.append((u,chain.chain[0].text));return True
        plugin.context.send_message=send
        plugin.admin_ids=lambda:['42']
        b.message_str='去群里笑笑我'
        assert h.group_target(b)==A
        assert 'congling_say_group' in await h.context(b)
        assert '已向' in await h.say_group(b,'哈哈望山又在调试啦')
        await h.say_group(b,'duplicate')
        assert sent==[(A,'哈哈望山又在调试啦')]
        assert '哈哈望山' in await h.context(group)
        assert '哈哈望山' in await h.context(b)
        h.members[C]='second'
        second=Event(C);await h.record(second,msg('13','second-group'))
        assert 'second-group' in await h.context(group) and 'hello' in await h.context(second)
        assert h.group_target(b)==''
        b.message_str='去42群说晚上好';assert h.group_target(b)==A
        b.message_str='比如去群里笑笑我';assert h.group_target(b) is None
        b.message_str='去群里笑笑我';plugin.admin_ids=lambda:[]
        assert h.group_target(b) is None
        assert not h.free_group
        await h.configure(dict(enabled=True,free_group=True,members=[A,B],revision=3))
        fresh=SessionHub(plugin);await fresh.start();assert fresh.free_group
        free=Event(B);free.message_str='大家今天好热闹呀'
        await h.record(free,msg('99',free.message_str))
        assert '自由跨群发言已开启' in await h.context(free)
        assert '已向' in await h.say_group(free,'大家晚上好')
        assert len(sent)==2 and sent[-1][0]==A
        free.message_str='别发到群里';assert h.group_target(free) is None
        free.message_str='去999群打声招呼';assert not h.group_target(free)
        free.message_str='好呀';await h.configure(dict(enabled=True,free_group=True,members=[A,B,C],revision=4))
        assert not h.group_target(free)
        free.message_str='去42群说你好';assert h.group_target(free)==A
        await h.configure(dict(enabled=True,free_group=False,members=[A,B],revision=5))
        assert h.group_target(free) is None
        for n in range(50):
            await h.record(Event(A),msg('bulk'+str(n),'history-'+str(n)+'-'+'文'*180))
        full=await h.context(free)
        assert free._cl_history_count>32 and 'history-0-' in full and 'history-49-' in full
        h.history_budget=2000
        compact=await h.context(free)
        assert 'history-49-' in compact and '[摘录]' in compact and 'history-0-' not in compact
        assert 0<free._cl_history_tokens<=2000
        h.history_budget=32000
        assert 'history-0-' in await h.context(free)
        from astrbot_plugin_congling.core.session_hub import HubDirectory
        await directory.configure(dict(action='create',name='第二组',enabled=True,members=[C],revision=0))
        other=directory.find(C)
        assert other.uid!=h.uid and other.turn is not h.turn
        try:await directory.configure(dict(id='default',name='组一',enabled=True,members=[A,B,C],revision=6))
        except ValueError as exc:assert '第二组' in str(exc)
        else:raise AssertionError('duplicate ownership')
        ev=Event(C);await directory.record(ev,msg('multi','only-in-second'))
        assert 'only-in-second' not in await h.context(free)
        await directory.enter(ev,request());assert other.turn.locked() and not h.turn.locked()
        await directory.sent(ev)
        again=HubDirectory(plugin);await again.start()
        assert again.find(C).uid==other.uid and again.find(B).uid==h.uid
        assert len((await again.state())['hubs'])==2
        again.close()
        updates=[]
        class Manager:
            async def get_curr_conversation_id(self,u):return 'local'
            async def get_conversation(self,u,cid):return NS(history='[]')
            async def update_conversation(self,*a,**kw):updates.append((a,kw))
        plugin.context.conversation_manager=Manager()
        free._cl_meter=True
        await h.track_usage(free,NS(input=101,output=22))
        report=await h.report(B)
        assert report.count('123 Token')==2 and '子会话' in report and '主会话' in report
        assert '选择' in await h.reset_scope(free,'') and not updates
        assert '只有' in await h.reset_scope(free,'主')
        await h.reset_scope(free,'子')
        assert updates==[((B,'local'),dict(history=[],token_usage=0))] and 'history-0-' in await h.context(free)
        plugin.admin_ids=lambda:['42']
        assert '已清理' in await h.reset_scope(free,'主')
        assert await h.history(h.members)==([],0) and len(updates)==1
        assert '123 Token' in await h.report(B)
        assert 'only-in-second' in str(await other.history(other.members))
        print('HUB_TEST_OK')
    finally:await plugin.terminate()
if __name__=='__main__':asyncio.run(run())
