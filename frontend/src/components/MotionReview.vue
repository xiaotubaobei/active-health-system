<template>
  <section class="motion-review" aria-label="视频与测量对照">
    <h4>对照视频查看动作</h4>
    <p class="muted">选择某次动作的开始、最低点或结束，可以定位视频。曲线仅展示二维膝角，不代表动作得分。</p>
    <template v-if="hasVideo">
      <video v-if="!videoError" ref="video" :src="videoUrl" controls playsinline preload="metadata"
        aria-label="本次训练视频" @timeupdate="updateTime" @loadedmetadata="ready = true"
        @error="videoError = true; ready = false" />
      <p v-else role="alert">视频暂时无法播放，可能已被移除或格式不受浏览器支持。测量数据仍可查看。
        <button type="button" class="secondary" @click="videoError = false; ready = false">重试播放</button>
      </p>
    </template>
    <p v-else class="muted">本次未保存可回看的视频，仍可查看曲线和动作区间。</p>
    <template v-if="duration > 0">
      <svg viewBox="0 0 600 200" role="img" aria-label="左右膝二维角度随时间变化，绿线为左膝，蓝线为右膝">
        <g v-for="angle in [0, 90, 180]" :key="angle">
          <line x1="40" x2="580" :y1="170-angle/180*150" :y2="170-angle/180*150" stroke="#ccd5d0" />
          <text x="0" :y="174-angle/180*150">{{ angle }}°</text>
        </g>
        <polyline v-for="(points, i) in left" :key="`l${i}`" :points="points" fill="none" stroke="#23734e" stroke-width="2" />
        <polyline v-for="(points, i) in right" :key="`r${i}`" :points="points" fill="none" stroke="#2868bc" stroke-width="2" />
        <line :x1="40+time/duration*540" :x2="40+time/duration*540" y1="20" y2="170" stroke="#b65322" stroke-width="2" />
        <text x="40" y="195">0 秒</text><text x="520" y="195">{{ duration.toFixed(1) }} 秒</text>
      </svg>
      <p>绿线：左膝　蓝线：右膝；缺失或相隔超过 0.5 秒的测量不连线。</p>
      <label>查看时刻：{{ time.toFixed(2) }} 秒
        <input type="range" min="0" :max="duration" step="0.1" :value="time" aria-label="查看测量时刻" @input="seek(Number($event.target.value))" />
      </label>
      <p v-if="current">当前附近测量：左膝 {{ degrees(current.left_knee_deg) }}，右膝 {{ degrees(current.right_knee_deg) }}，躯干投影倾角 {{ degrees(current.trunk_tilt_deg) }}。</p>
      <p v-else class="muted">该时刻附近没有有效测量，不能补成零值。</p>
    </template>
    <label v-if="reps.length">选择动作
      <select v-model.number="selected" aria-label="选择回看的动作">
        <option v-for="(_, i) in reps" :key="i" :value="i">第 {{ i + 1 }} 次</option>
      </select>
    </label>
    <div v-if="rep" class="review-actions">
      <button type="button" class="secondary" @click="seek(rep.start_sec)">定位开始</button>
      <button type="button" class="secondary" @click="seek(rep.bottom_sec)">定位最低点</button>
      <button type="button" class="secondary" @click="seek(rep.end_sec)">定位结束</button>
    </div>
    <p v-if="seekMessage" role="status">{{ seekMessage }}</p>
  </section>
</template>

<script setup>
import { computed, ref } from 'vue';
import api from '../api/client';
import { kneeSegments, nearestMeasurement } from '../utils/motionReview';
const props = defineProps({ motion: { type: Object, required: true }, sessionId: { type: Number, required: true }, hasVideo: Boolean });
const video = ref(null), ready = ref(false), videoError = ref(false), time = ref(0), selected = ref(0), seekMessage = ref('');
const videoUrl = computed(() => `${api.defaults.baseURL}/reports/${props.sessionId}/video`);
const curve = computed(() => Array.isArray(props.motion.curve) ? props.motion.curve : []);
const reps = computed(() => (props.motion.rep_intervals || []).filter(r => [r.start_sec, r.bottom_sec, r.end_sec].every(Number.isFinite)));
const rep = computed(() => reps.value[selected.value]);
const duration = computed(() => [...curve.value.map(p => p.time_sec), ...reps.value.map(r => r.end_sec)].reduce((max, t) => Number.isFinite(t) ? Math.max(max, t) : max, 0));
const left = computed(() => kneeSegments(curve.value, 'left_knee_deg', duration.value));
const right = computed(() => kneeSegments(curve.value, 'right_knee_deg', duration.value));
const current = computed(() => nearestMeasurement(curve.value, time.value));
function degrees(n) { return Number.isFinite(n) ? `${n.toFixed(1)}°` : '未测得'; }
function seek(value) {
  if (!Number.isFinite(value)) return;
  time.value = Math.max(0, Math.min(duration.value, value));
  seekMessage.value = '';
  if (video.value && ready.value) {
    video.value.pause();
    video.value.currentTime = Math.min(time.value, video.value.duration || time.value);
  } else if (props.hasVideo) seekMessage.value = '已定位测量数据；请等待视频加载后再定位画面。';
}
function updateTime() { time.value = Math.min(duration.value, video.value?.currentTime || 0); }
</script>

<style scoped>
.motion-review { margin: 18px 0; padding: 14px; border: 1px solid var(--line); border-radius: 8px; }
video { display: block; width: 100%; max-height: 420px; background: #111; margin-bottom: 16px; }
svg { display: block; width: 100%; max-width: 900px; }
text { font-size: 13px; fill: currentColor; }
input[type=range] { display: block; width: 100%; min-height: 44px; }
select { margin-left: 12px; min-height: 44px; }
.review-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
button { min-height: 44px; }
</style>
