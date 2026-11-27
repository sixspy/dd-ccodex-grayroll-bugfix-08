import { api } from "../api.js";
const { ref, onMounted, watch } = Vue;

// BUGFIX-08：远程推送按甲路径展示——演练零正式写，仅实推写正式备注，当日封盘。
export const StubsView = {
  props: { presetFlagId: { type: Number, default: null } },
  setup(props) {
    const remote = ref(null); const exp = ref(null); const err = ref(""); const msg = ref("");
    const form = ref({ flag_id: 1, note: "push-rehearsal" });
    const dry = ref(null); const state = ref(null); const ledger = ref(null);
    const busy = ref(false);

    async function reload() {
      err.value = "";
      try {
        remote.value = await api("/api/stubs/remote-push");
        exp.value = await api("/api/stubs/experiment-bridge");
        state.value = await api(`/api/history/remote-push/state/${form.value.flag_id}`);
        ledger.value = await api(`/api/history/remote-push?flag_id=${form.value.flag_id}`);
      } catch (e) { err.value = e.message || String(e); }
    }
    async function reloadState() {
      try {
        state.value = await api(`/api/history/remote-push/state/${form.value.flag_id}`);
        ledger.value = await api(`/api/history/remote-push?flag_id=${form.value.flag_id}`);
      } catch (e) { err.value = e.message || String(e); }
    }
    async function run(dryRun) {
      err.value = ""; msg.value = ""; dry.value = null; busy.value = true;
      try {
        const q = `dry_run=${dryRun}&flag_id=${form.value.flag_id}&note=${encodeURIComponent(form.value.note)}`;
        const res = await api(`/api/stubs/remote-push/run?${q}`, { method: "POST", body: "{}" });
        dry.value = res;
        msg.value = dryRun ? "演练完成：正式区零增，未写备注。" : "实推完成：正式备注已写并记账，当日封盘。";
        await reloadState();
      } catch (e) { err.value = e.message || String(e); }
      finally { busy.value = false; }
    }
    onMounted(() => {
      if (props.presetFlagId) form.value.flag_id = props.presetFlagId;
      reload();
    });
    watch(() => props.presetFlagId, (v) => {
      if (v) { form.value.flag_id = v; reloadState(); }
    });
    return { remote, exp, err, msg, form, dry, state, ledger, busy, run, reload, reloadState };
  },
  template: `
  <div class="grid">
    <div class="panel span-6">
      <h2>远程配置推送</h2>
      <p class="hint">甲路径：演练只读预览、正式区零增、拒写备注；仅实推才写正式备注，同事务落历史与审计，成功后当日封盘。</p>
      <div class="field"><label>开关ID</label><input type="number" v-model.number="form.flag_id" /></div>
      <div class="field"><label>推送备注</label><input v-model="form.note" /></div>
      <button class="btn secondary" :disabled="busy" @click="run(true)">演练（dry_run）</button>
      <button class="btn" :disabled="busy" @click="run(false)" style="margin-left:0.4rem">实推并写正式备注</button>
      <p class="muted" v-if="msg">{{ msg }}</p>
      <div class="err" v-if="err">{{ err }}</div>
      <pre v-if="dry" style="margin-top:0.8rem">{{ dry }}</pre>
    </div>
    <div class="panel span-6">
      <h2>推送状态</h2>
      <p class="muted" v-if="state">
        当日封盘：<span class="pill" :class="{'danger': state.sealed}">{{ state.sealed ? '已封盘，拒写' : '未封盘' }}</span>
        · 争用留痕 {{ state.contention_count }} 次
      </p>
      <pre v-if="state">{{ state }}</pre>
      <h2 style="margin-top:1rem">远程推送留痕</h2>
      <table v-if="ledger">
        <thead><tr><th>动作</th><th>详情</th><th>操作者</th></tr></thead>
        <tbody>
          <tr v-for="it in ledger.items" :key="it.id"><td>{{ it.action }}</td><td>{{ it.detail }}</td><td>{{ it.actor }}</td></tr>
        </tbody>
      </table>
      <p class="muted" v-if="ledger && !ledger.items.length">暂无实推记录。</p>
      <button class="btn secondary" style="margin-top:0.7rem" @click="reloadState">刷新</button>
    </div>
    <div class="panel span-12">
      <h2>实验平台桥接空桩</h2>
      <p class="muted">题面可点名；当前仍固定 501。</p>
      <pre>{{ exp }}</pre>
      <p class="footer-note">远程推送底层状态：{{ remote && remote.note }}</p>
    </div>
  </div>`
};
