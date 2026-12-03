<template>
  <section aria-label="测量汇总与采集问题">
    <template v-if="motion.quality">
      <h4>哪些画面没有用于测量</h4>
      <p>按视频时长和采样频率预计 {{ motion.quality.expected_frames }} 个采样时刻；
        约 {{ motion.quality.missing_pose_frames }} 个时刻没有姿态记录，
        已返回的记录中另有 {{ motion.rejected_frames || 0 }} 帧未通过检查。</p>
      <ul v-if="rejections.length">
        <li v-for="item in rejections" :key="item.key">{{ item.label }}：{{ item.count }} 帧</li>
      </ul>
      <p v-if="motion.quality.max_valid_gap_sec > 0.5">有效测量之间最长中断 {{ motion.quality.max_valid_gap_sec }} 秒，跨断点的动作没有合并计次。</p>
      <template v-if="motion.capture_guidance?.length">
        <h4>下次怎么拍</h4>
        <ul><li v-for="item in motion.capture_guidance" :key="item">{{ item }}</li></ul>
      </template>
    </template>
    <template v-if="rows.length">
      <h4>本次测量汇总</h4>
      <p class="muted">角度统计来自整段视频的有效测量；耗时统计只包含识别到的完整周期。中位数表示这些测量的中间值，不是标准值或达标要求。</p>
      <div class="summary-table">
        <table>
          <thead><tr><th>测量项目</th><th>有效样本</th><th>最小值</th><th>中位数</th><th>最大值</th></tr></thead>
          <tbody><tr v-for="row in rows" :key="row.key">
            <th scope="row">{{ row.label }}</th><td>{{ row.stats.samples }} {{ row.unit === '秒' ? '次' : '帧' }}</td>
            <td>{{ value(row.stats.min, row.unit) }}</td><td>{{ value(row.stats.median, row.unit) }}</td><td>{{ value(row.stats.max, row.unit) }}</td>
          </tr></tbody>
        </table>
      </div>
    </template>
  </section>
</template>

<script setup>
import { computed } from 'vue';
const props = defineProps({ motion: { type: Object, required: true } });
const reasonLabels = {
  multiple_people: '检测到多人，无法确认是否始终为同一训练者',
  no_person: '未检测到人体',
  leg_keypoints: '髋、膝或踝关键点缺失、置信度不足或超出画面',
  leg_geometry: '腿部关键点重叠或可见长度过短',
  invalid_timestamp: '时间戳无效、重复、倒序或超出视频时长',
  invalid_frame: '姿态记录格式无效',
};
const rejections = computed(() => Object.entries(props.motion.quality?.rejection_reasons || {})
  .filter(([, count]) => Number.isSafeInteger(count) && count > 0)
  .map(([key, count]) => ({ key, count, label: reasonLabels[key] || '其他无效姿态记录' })));
const rows = computed(() => [
  ['left_knee_deg', '左膝二维角度', '°', props.motion.measurement_summary],
  ['right_knee_deg', '右膝二维角度', '°', props.motion.measurement_summary],
  ['trunk_tilt_deg', '躯干投影倾角', '°', props.motion.measurement_summary],
  ['descent_sec', '每次下蹲耗时', '秒', props.motion.cycle_summary],
  ['ascent_sec', '每次起身耗时', '秒', props.motion.cycle_summary],
].map(([key, label, unit, source]) => ({ key, label, unit, stats: source?.[key] }))
  .filter(row => row.stats?.samples > 0));
function value(n, unit) { return Number.isFinite(n) ? `${n.toFixed(unit === '°' ? 1 : 2)} ${unit}` : '未测得'; }
</script>

<style scoped>
.summary-table { overflow-x: auto; }
th, td { text-align: left; white-space: nowrap; }
</style>
