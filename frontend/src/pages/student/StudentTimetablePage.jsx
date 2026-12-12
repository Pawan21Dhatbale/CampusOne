import React, { useState, useEffect } from 'react';
import { studentApi } from '../../api/studentApi';
import { LoadingSpinner } from '../../components/LoadingSpinner';
import { Calendar, Clock, MapPin, User, ArrowLeftRight } from 'lucide-react';

const daysOfWeek = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

export const StudentTimetablePage = () => {
  const [timetable, setTimetable] = useState([]);
  const [weekDates, setWeekDates] = useState({});
  const [upcomingSwaps, setUpcomingSwaps] = useState([]);
  const [weekOffset, setWeekOffset] = useState(0);
  const [loading, setLoading] = useState(true);

  const todayDate = new Date().toISOString().split('T')[0];
  const todayDayName = new Date().toLocaleDateString('en-US', { weekday: 'long' });

  useEffect(() => {
    loadTimetable();
  }, [weekOffset]);

  const loadTimetable = async () => {
    setLoading(true);
    try {
      const res = await studentApi.getTimetable({ week_offset: weekOffset });
      if (res.success && res.data) {
        setTimetable(res.data.timetable || []);
        setWeekDates(res.data.week_dates || {});
        setUpcomingSwaps(res.data.upcoming_swaps || []);
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  if (loading) return <LoadingSpinner text="Loading class timetable..." />;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-white sm:text-2xl">
            Class Weekly Timetable
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            Scheduled class lectures with live updates for faculty swaps and subject changes
          </p>
        </div>

        <div className="inline-flex self-start rounded-xl border border-slate-200 bg-white p-1 dark:border-slate-700 dark:bg-slate-900">
          <button
            type="button"
            onClick={() => setWeekOffset(0)}
            className={`rounded-lg px-3 py-1.5 text-xs font-bold transition ${
              weekOffset === 0
                ? 'bg-indigo-600 text-white shadow-sm'
                : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white'
            }`}
          >
            This Week
          </button>
          <button
            type="button"
            onClick={() => setWeekOffset(1)}
            className={`rounded-lg px-3 py-1.5 text-xs font-bold transition ${
              weekOffset === 1
                ? 'bg-indigo-600 text-white shadow-sm'
                : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white'
            }`}
          >
            Next Week
          </button>
        </div>
      </div>

      {upcomingSwaps.length > 0 && (
        <div className="rounded-2xl border border-purple-200 bg-purple-50/80 p-4 text-xs dark:border-purple-900/60 dark:bg-purple-950/30">
          <div className="flex items-start gap-2.5">
            <ArrowLeftRight className="h-4 w-4 text-purple-600 dark:text-purple-400 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <p className="font-bold text-purple-900 dark:text-purple-200">
                Swapped Lecture Schedule Updates
              </p>
              {upcomingSwaps.map((sw) => (
                <p key={sw.id} className="text-purple-800 dark:text-purple-300">
                  &bull; <strong>{sw.target_date} ({sw.day_of_week}, {sw.start_time}-{sw.end_time}):</strong>{' '}
                  <strong>{sw.new_subject_name}</strong> by <strong>{sw.new_faculty_name}</strong> in place of{' '}
                  {sw.original_faculty_name} ({sw.original_subject_name})
                </p>
              ))}
            </div>
          </div>
        </div>
      )}

      <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
        {daysOfWeek.map((day) => {
          const dayEntries = timetable.filter((t) => t.day_of_week === day);
          const dayDateStr = weekDates[day];
          const isToday = dayDateStr ? dayDateStr === todayDate : (weekOffset === 0 && day === todayDayName);

          return (
            <div
              key={day}
              className={`rounded-2xl border p-5 shadow-sm transition ${
                isToday
                  ? 'border-indigo-400 bg-indigo-50/20 ring-1 ring-indigo-400 dark:border-indigo-600 dark:bg-indigo-950/20'
                  : 'border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900'
              }`}
            >
              <div className="flex items-center justify-between border-b border-slate-100 pb-3 dark:border-slate-800">
                <span className="font-bold text-sm text-slate-900 dark:text-white flex items-center gap-2">
                  <Calendar className={`h-4 w-4 ${isToday ? 'text-indigo-600 dark:text-indigo-400' : 'text-slate-400'}`} />
                  {day}
                  {dayDateStr && (
                    <span className="text-[10px] font-medium text-slate-400">
                      ({dayDateStr})
                    </span>
                  )}
                  {isToday && (
                    <span className="rounded-full bg-indigo-600 px-2 py-0.5 text-[10px] font-bold text-white uppercase">
                      Today
                    </span>
                  )}
                </span>
                <span className="text-[10px] font-bold text-slate-400 bg-slate-100 dark:bg-slate-800 px-2 py-0.5 rounded-full">
                  {dayEntries.length} lectures
                </span>
              </div>

              <div className="mt-3 space-y-3">
                {dayEntries.length === 0 ? (
                  <p className="py-6 text-center text-xs text-slate-400">No lectures scheduled</p>
                ) : (
                  dayEntries.map((e) => (
                    <div
                      key={e.id}
                      className={`rounded-xl border p-3 text-xs ${
                        e.is_swapped
                          ? 'border-purple-300 bg-purple-50/70 dark:border-purple-800 dark:bg-purple-950/25'
                          : 'border-slate-100 bg-slate-50/70 dark:border-slate-800 dark:bg-slate-800/40'
                      }`}
                    >
                      <div>
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-[10px] font-bold text-indigo-600 dark:text-indigo-400">
                            {e.subject_code}
                          </span>
                          {e.is_swapped && (
                            <span className="rounded-full bg-purple-600 px-2 py-0.5 text-[9px] font-bold text-white uppercase">
                              Swapped
                            </span>
                          )}
                        </div>
                        <h4 className="font-bold text-slate-900 dark:text-white mt-0.5">
                          {e.subject_name}
                        </h4>
                        {e.is_swapped && (
                          <p className="text-[10px] font-semibold text-purple-700 dark:text-purple-300 mt-0.5">
                            In place of {e.original_faculty_name} ({e.original_subject_name})
                          </p>
                        )}
                      </div>

                      <div className="mt-2 flex items-center justify-between text-[11px] text-slate-500">
                        <span className="flex items-center gap-1 font-semibold text-slate-800 dark:text-slate-200">
                          <Clock className="h-3.5 w-3.5 text-indigo-500" />
                          {e.start_time} - {e.end_time}
                        </span>
                        <span className="flex items-center gap-1">
                          <MapPin className="h-3.5 w-3.5 text-slate-400" />
                          {e.room_number || 'Room TBD'}
                        </span>
                      </div>

                      <div className="mt-2 pt-2 border-t border-slate-200/60 dark:border-slate-700/60 text-[10px] text-slate-500 flex items-center gap-1">
                        <User className="h-3 w-3" /> {e.faculty_name}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
