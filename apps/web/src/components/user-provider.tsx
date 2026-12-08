"use client";

import { ApiError, getMe, logout as apiLogout, type UserResponse } from "@fivo/api";
import { useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";

import { clearAccountState } from "@/lib/account-state";

interface UserContextValue {
  user: UserResponse | null;
  loading: boolean;
  logout: () => void;
  refreshUser: () => Promise<void>;
  setUser: (user: UserResponse) => void;
}

const UserContext = createContext<UserContextValue>({
  user: null,
  loading: true,
  logout: () => {},
  refreshUser: async () => {},
  setUser: () => {},
});

export function useUser() {
  return useContext(UserContext);
}

function isAuthFailure(err: unknown): boolean {
  return err instanceof ApiError && (err.status === 401 || err.status === 403);
}

export function UserProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<UserResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshUser = useCallback(async () => {
    try {
      const u = await getMe();
      setUser(u);
    } catch (err) {
      if (isAuthFailure(err)) {
        apiLogout();
        clearAccountState();
        router.replace("/login");
      }
    }
  }, [router]);

  useEffect(() => {
    let alive = true;
    getMe()
      .then((u) => {
        if (alive) {
          setUser(u);
          setLoading(false);
        }
      })
      .catch((err) => {
        if (!alive) return;
        setLoading(false);
        // Only a rejected token ends the session. A network blip, a 5xx or
        // a backend restart used to log people out mid-task.
        if (isAuthFailure(err)) {
          apiLogout();
          clearAccountState();
          router.replace("/login");
        }
      });
    return () => {
      alive = false;
    };
  }, [router]);

  const logout = useCallback(() => {
    apiLogout();
    clearAccountState();
    router.replace("/login");
  }, [router]);

  return (
    <UserContext.Provider
      value={{ user, loading, logout, refreshUser, setUser }}
    >
      {children}
    </UserContext.Provider>
  );
}
