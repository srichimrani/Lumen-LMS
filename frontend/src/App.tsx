import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AuthProvider } from "./lib/auth";
import { ConfigProvider } from "./lib/config";
import { ToastProvider } from "./components/ui/Toast";
import { AppShell } from "./components/layout/AppShell";
import { GuestOnly, RequireRole, RootRedirect } from "./components/layout/Guards";
import Login from "./pages/auth/Login";
import Register from "./pages/auth/Register";
import ForgotPassword from "./pages/auth/ForgotPassword";
import ResetPassword from "./pages/auth/ResetPassword";
import Profile from "./pages/shared/Profile";
import ChangePassword from "./pages/shared/ChangePassword";
import StudentDashboard from "./pages/student/Dashboard";
import StudentAssignments from "./pages/student/Assignments";
import StudentAssignmentDetail from "./pages/student/AssignmentDetail";
import SubmitAssignment from "./pages/student/SubmitAssignment";
import MySubmissions from "./pages/student/MySubmissions";
import TeacherDashboard from "./pages/teacher/Dashboard";
import TeacherAssignments from "./pages/teacher/Assignments";
import AssignmentForm from "./pages/teacher/AssignmentForm";
import TeacherSubmissions from "./pages/teacher/Submissions";
import SubmissionDetail from "./pages/teacher/SubmissionDetail";
import SimilarityOverview from "./pages/teacher/SimilarityOverview";
import SimilarityReport from "./pages/teacher/SimilarityReport";
import Students from "./pages/teacher/Students";
import StudentDetail from "./pages/teacher/StudentDetail";
import Courses from "./pages/teacher/Courses";
import CourseDetail from "./pages/teacher/CourseDetail";
import TeacherAssignmentDetail from "./pages/teacher/AssignmentDetail";
import StudentGrades from "./pages/student/Grades";
import MyCourses from "./pages/student/MyCourses";
import ExploreCourses from "./pages/student/ExploreCourses";
import StudentCourseDetail from "./pages/student/CourseDetail";
import NotFoundPage, { NotFound } from "./pages/NotFound";

export default function App() {
  return (
    <BrowserRouter>
      <ConfigProvider>
        <AuthProvider>
          <ToastProvider>
            <Routes>
              <Route path="/" element={<RootRedirect />} />
              <Route path="/login" element={<GuestOnly><Login key="student" portal="student" /></GuestOnly>} />
              <Route path="/teacher/login" element={<GuestOnly><Login key="teacher" portal="teacher" /></GuestOnly>} />
              <Route path="/register" element={<GuestOnly><Register key="student" portal="student" /></GuestOnly>} />
              <Route path="/teacher/register" element={<GuestOnly><Register key="teacher" portal="teacher" /></GuestOnly>} />
              <Route path="/forgot-password" element={<ForgotPassword />} />
              <Route path="/reset-password" element={<ResetPassword />} />

              <Route path="/student" element={<RequireRole role="student"><AppShell /></RequireRole>}>
                <Route index element={<StudentDashboard />} />
                <Route path="assignments" element={<StudentAssignments />} />
                <Route path="assignments/:id" element={<StudentAssignmentDetail />} />
                <Route path="assignments/:id/submit" element={<SubmitAssignment />} />
                <Route path="submissions" element={<MySubmissions />} />
                <Route path="grades" element={<StudentGrades />} />
                <Route path="courses" element={<MyCourses />} />
                <Route path="courses/explore" element={<ExploreCourses />} />
                <Route path="courses/:id" element={<StudentCourseDetail />} />
                <Route path="profile" element={<Profile />} />
                <Route path="password" element={<ChangePassword />} />
                <Route path="*" element={<NotFound inApp />} />
              </Route>

              <Route path="/teacher" element={<RequireRole role="teacher"><AppShell /></RequireRole>}>
                <Route index element={<TeacherDashboard />} />
                <Route path="assignments" element={<TeacherAssignments />} />
                <Route path="assignments/new" element={<AssignmentForm />} />
                <Route path="assignments/:id" element={<TeacherAssignmentDetail />} />
                <Route path="assignments/:id/edit" element={<AssignmentForm key="edit" />} />
                <Route path="assignments/:id/similarity" element={<SimilarityOverview />} />
                <Route path="courses" element={<Courses />} />
                <Route path="courses/:id" element={<CourseDetail />} />
                <Route path="students/:id" element={<StudentDetail />} />
                <Route path="submissions" element={<TeacherSubmissions />} />
                <Route path="submissions/:id" element={<SubmissionDetail />} />
                <Route path="submissions/:id/similarity" element={<SimilarityReport />} />
                <Route path="students" element={<Students />} />
                <Route path="profile" element={<Profile />} />
                <Route path="password" element={<ChangePassword />} />
                <Route path="*" element={<NotFound inApp />} />
              </Route>

              <Route path="*" element={<NotFoundPage />} />
            </Routes>
          </ToastProvider>
        </AuthProvider>
      </ConfigProvider>
    </BrowserRouter>
  );
}
