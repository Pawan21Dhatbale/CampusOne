import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { facultyApi } from '../../api/facultyApi';
import { LoadingSpinner } from '../../components/LoadingSpinner';
import { StatsCard } from '../../components/StatsCard';
import {
  Calendar,
  CheckCircle2,
  AlertCircle,
  Clock,
  Pencil,
  ClipboardCheck,
  Search,
  CalendarCheck,
} from 'lucide-react';

export const FacultyHistoryPage = () => {
  const [scheduleLog, setScheduleLog] = useState([]);
  const [summary, setSummary] = useState({ total_scheduled: 0, marked_count: 0, not_marked_count: 0 });
  const [days, setDays] = useState(30);
  const [statusFilter, setStatusFilter] = useState('ALL'); // 'ALL' | 'NOT_MARKED' | 'MARKED'
  const [searchQuery, setSearchQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();

  useEffect(() => {
    loadHistory();
  }, [days]);

  const loadHistory = async () => {
    setLoading(true);
    try {
      const res = await facultyApi.getHistory({ days });
      if (res.success && res.data) {
        setScheduleLog(res.data.schedule_log || res.data.sessions || []);
        setSummary(
          res.data.summary || {
            total_scheduled: (res.data.sessions || []).length,
            marked_count: (res.data.sessions || []).length,
            not_marked_count: 0,
          }
        );
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  const filteredLog = scheduleLog.filter((item) => {
    if (statusFilter === 'MARKED' && !item.is_marked) return false;
    if (statusFilter === 'NOT_MARKED' && item.is_marked) return false;

    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      const matches =
        String(item.lecture_date || '').toLowerCase().includes(q) ||
        String(item.day_of_week || '').toLowerCase().includes(q) ||
        String(item.subject_name || '').toLowerCase().includes(q) ||
        String(item.subject_code || '').toLowerCase().includes(q) ||
        String(item.class_code || '').toLowerCase().includes(q);
      if (!matches) return false;
    }
    return true;
  });

  if (loading) return <LoadingSpinner text="Loading attendance history & missed dates..." />;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-white sm:text-2xl">
            Attendance History &amp; Missed Dates
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            Track which dates were marked or missed, mark forgotten attendance later, or edit previously marked records
          </p>
        </div>

        <select
          value={days}
          onChange={(e) => setDays(Number(e.target.value))}
          className="self-start rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 focus:border-indigo-600 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-white"
        >
          <option value={7}>Last 7 Days</option>
          <option value={14}>Last 14 Days</option>
          <option value={30}>Last 30 Days</option>
          <option value={60}>Last 60 Days</option>
          <option value={90}>Last 90 Days</option>
        </select>
      </div>

      {/* Summary Stats */}
      <div className="grid gap-4 sm:grid-cols-3">
        <StatsCard
          title={`Scheduled (${days}d)`}
          value={summary.total_scheduled || 0}
          subtitle="Total lectures in selected range"
          icon={CalendarCheck}
          color="indigo"
        />
        <StatsCard
          title="Marked"
          value={summary.marked_count || 0}
          subtitle="Attendance recorded & editable"
          icon={CheckCircle2}
          color="green"
        />
        <StatsCard
          title="Not Marked"
          value={summary.not_marked_count || 0}
          subtitle="Available to mark afterwards"
          icon={AlertCircle}
          color={summary.not_marked_count > 0 ? 'amber' : 'blue'}
        />
      </div>

      {/* Filter & Search Bar */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center justify-between rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-slate-900">
        <div className="relative flex-1 max-w-sm">
          <input
            type="text"
            placeholder="Filter by date, day, subject, or class..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 pl-9 text-xs focus:border-indigo-600 focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-white"
          />
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
        </div>

        <div className="inline-flex rounded-xl border border-slate-200 bg-slate-50 p-1 dark:border-slate-800 dark:bg-slate-800">
          <button
            type="button"
            onClick={() => setStatusFilter('ALL')}
            className={`rounded-lg px-3 py-1 text-xs font-bold transition ${
              statusFilter === 'ALL'
                ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-900 dark:text-white'
                : 'text-slate-500 hover:text-slate-900 dark:text-slate-400'
            }`}
          >
            All ({scheduleLog.length})
          </button>
          <button
            type="button"
            onClick={() => setStatusFilter('NOT_MARKED')}
            className={`rounded-lg px-3 py-1 text-xs font-bold transition ${
              statusFilter === 'NOT_MARKED'
                ? 'bg-amber-600 text-white shadow-sm'
                : 'text-amber-700 hover:text-amber-800 dark:text-amber-400'
            }`}
          >
            Not Marked ({summary.not_marked_count || 0})
          </button>
          <button
            type="button"
            onClick={() => setStatusFilter('MARKED')}
            className={`rounded-lg px-3 py-1 text-xs font-bold transition ${
              statusFilter === 'MARKED'
                ? 'bg-emerald-600 text-white shadow-sm'
                : 'text-emerald-700 hover:text-emerald-800 dark:text-emerald-400'
            }`}
          >
            Marked ({summary.marked_count || 0})
          </button>
        </div>
      </div>

      {/* History & Missed Dates Table */}
      <div className="rounded-2xl border border-slate-200 bg-white shadow-sm dark:border-slate-800 dark:bg-slate-900 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-100 bg-slate-50/75 dark:border-slate-800 dark:bg-slate-800/40 text-slate-500 font-semibold uppercase">
              <tr>
                <th className="py-3 px-4">Lecture Date</th>
                <th className="py-3 px-4">Subject</th>
                <th className="py-3 px-4">Class</th>
                <th className="py-3 px-4">Time</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4">Turnout</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {filteredLog.length === 0 ? (
                <tr>
                  <td colSpan="7" className="py-8 text-center text-slate-400">
                    No lecture dates found matching your filter.
                  </td>
                </tr>
              ) : (
                filteredLog.map((item) => (
                  <tr
                    key={item.id}
                    className={`transition ${
                      !item.is_marked
                        ? 'bg-amber-50/30 hover:bg-amber-50/70 dark:bg-amber-950/10 dark:hover:bg-amber-950/20'
                        : 'hover:bg-slate-50 dark:hover:bg-slate-800/50'
                    }`}
                  >
                    <td className="py-3 px-4">
                      <div className="font-semibold text-slate-900 dark:text-white flex items-center gap-1.5">
                        <Calendar className="h-3.5 w-3.5 text-indigo-500" />
                        {item.lecture_date}
                      </div>
                      <span className="text-[11px] text-slate-400">{item.day_of_week}</span>
                    </td>
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-1.5">
                        <span className="font-bold text-slate-800 dark:text-slate-200">{item.subject_name}</span>
                        {item.is_swapped && (
                          <span className="rounded-full bg-purple-100 px-1.5 py-0.5 text-[9px] font-bold text-purple-700 dark:bg-purple-950 dark:text-purple-300 uppercase">
                            Swapped
                          </span>
                        )}
                      </div>
                      <span className="text-[11px] font-mono text-slate-400">{item.subject_code}</span>
                    </td>
                    <td className="py-3 px-4">
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-bold text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                        {item.class_code} - Sec {item.section}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-slate-500">
                      {item.start_time} - {item.end_time}
                    </td>
                    <td className="py-3 px-4">
                      {item.is_marked ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 text-[10px] font-bold text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300">
                          <CheckCircle2 className="h-3 w-3" /> Marked
                        </span>
                      ) : item.mark_status === 'PENDING' ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-[10px] font-bold text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                          <Clock className="h-3 w-3" /> Pending Today
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2.5 py-0.5 text-[10px] font-bold text-rose-800 dark:bg-rose-950/60 dark:text-rose-300">
                          <AlertCircle className="h-3 w-3" /> Not Marked
                        </span>
                      )}
                    </td>
                    <td className="py-3 px-4">
                      {item.is_marked ? (
                        <div>
                          <span className="font-semibold text-slate-800 dark:text-slate-200">
                            {item.present_count} / {item.total_students}
                          </span>
                          <span
                            className={`ml-2 font-bold ${
                              item.attendance_percentage >= 85
                                ? 'text-emerald-600 dark:text-emerald-400'
                                : item.attendance_percentage >= 75
                                ? 'text-amber-600 dark:text-amber-400'
                                : 'text-rose-600 dark:text-rose-400'
                            }`}
                          >
                            ({item.attendance_percentage}%)
                          </span>
                        </div>
                      ) : (
                        <span className="text-slate-400">—</span>
                      )}
                    </td>
                    <td className="py-3 px-4 text-right">
                      {item.is_marked ? (
                        <button
                          onClick={() => navigate(`/faculty/attendance/${item.timetable_entry_id}?date=${item.lecture_date}`)}
                          className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 dark:border-indigo-900 dark:bg-indigo-950/40 dark:text-indigo-300 transition"
                        >
                          <Pencil className="h-3.5 w-3.5" /> Inspect / Edit
                        </button>
                      ) : (
                        <button
                          onClick={() => navigate(`/faculty/attendance/${item.timetable_entry_id}?date=${item.lecture_date}`)}
                          className="inline-flex items-center gap-1 rounded-lg bg-amber-600 px-3 py-1 text-xs font-bold text-white hover:bg-amber-700 shadow-sm transition"
                        >
                          <ClipboardCheck className="h-3.5 w-3.5" /> Mark Attendance
                        </button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
