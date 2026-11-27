import { api } from "../api.js";
const { ref, onMounted } = Vue;
export const HistoryView = {
  setup() {
    const items = ref([]); const err = ref("");
    const pushLog = ref(null); const pushErr = ref("");
    async function reload() {
      try { items.value = (await api("/api/history")).items || []; }
      catch (e) { err.value = e.message || String(e); }
    }
    async function reloadPush() {
      pushErr.value = "";
      try { pushLog.value = await api("/api/history/remote-push"); }
      catch (e) { pushErr.value = e.message || String(e); }
    }
    onMounted(() => { reload(); reloadPush(); });
    return { items, err, pushLog, pushErr, reload, reloadPush };
  },
  template: `
  <div class="grid">
    <div class="panel span-12">
      <h2>远程推送留痕</h2>
      <p class="hint">仅实推落正式历史与封盘；演练零写不留历史。败方争用单独留痕。</p>
      <div class="err" v-if="pushErr">{{ pushErr }}</div>
      <table v-if="pushLog">
        <thead><tr><th>开关</th><th>详情</th><th>操作者</th><th>正式备注</th></tr></thead>
        <tbody>
          <tr v-for="it in pushLog.items" :key="it.id">
            <td>{{ it.flag_key || it.flag_id }}</td><td>{{ it.detail }}</td><td>{{ it.actor }}</td>
            <td class="muted">{{ it.official_note }}</td>
          </tr>
        </tbody>
      </table>
      <p class="muted" v-if="pushLog && !pushLog.items.length">暂无远程推送记录。</p>
      <h2 style="margin-top:1rem">当日封盘</h2>
      <p class="muted" v-if="pushLog && pushLog.seals.length">
        <span v-for="s in pushLog.seals" :key="s.flag_id" style="margin-right:0.8rem">
          #{{ s.flag_id }} <span class="pill" :class="{'danger': s.sealed}">{{ s.sealed ? '已封盘' : '未封盘' }}</span>
        </span>
      </p>
      <p class="muted" v-if="pushLog && !pushLog.seals.length">暂无封盘记录。</p>
      <h2 style="margin-top:1rem">并发争用</h2>
      <table v-if="pushLog && pushLog.contention.length">
        <thead><tr><th>锁键</th><th>败方</th><th>胜方</th></tr></thead>
        <tbody>
          <tr v-for="c in pushLog.contention" :key="c.id"><td><code>{{ c.lock_key }}</code></td><td>{{ c.loser }}</td><td>{{ c.winner }}</td></tr>
        </tbody>
      </table>
      <p class="muted" v-else>暂无争用留痕。</p>
      <button class="btn secondary" style="margin-top:0.7rem" @click="reloadPush">刷新</button>
    </div>
    <div class="panel span-12">
      <h2>变更历史</h2>
      <div class="err" v-if="err">{{ err }}</div>
      <table>
        <thead><tr><th>时间动作</th><th>开关</th><th>环境</th><th>详情</th><th>操作者</th></tr></thead>
        <tbody>
          <tr v-for="it in items" :key="it.id">
            <td>{{ it.action }}</td><td>{{ it.flag_key || '-' }}</td><td>{{ it.env_code || '-' }}</td>
            <td>{{ it.detail }}</td><td>{{ it.actor }}</td>
          </tr>
        </tbody>
      </table>
      <button class="btn secondary" style="margin-top:0.7rem" @click="reload">刷新</button>
    </div>
  </div>`
};
