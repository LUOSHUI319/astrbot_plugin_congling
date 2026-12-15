function lifeOverview(st){
 if(!st.enabled)return '自动同步已关闭';
 if(!st.use_congling)return '请在生活的唤醒规则中开启从绫协作';
 if(!st.persona_match)return '双方人格不一致，已有副本保留';
 const o=st.overview;
 if(!o)return '已连接生活插件';
 if(!o.enabled)return '自主唤醒已暂停，手札仍可同步';
 const next=o.next_at?new Date(o.next_at).toLocaleString('zh-CN',{timeZone:o.timezone}):'暂无';
 return `下个定时任务 ${next} · 空闲心跳${o.heartbeat?'开启':'关闭'} · 详细安排在「自有日常」管理`;
}
