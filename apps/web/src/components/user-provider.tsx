"use client";

import { getMe, logout as apiLogout, type UserResponse } from "@fivo/api";
import { useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";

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

export function UserProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<UserResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshUser = useCallback(async () => {
    try {
      const u = await getMe();
      setUser(u);
    } catch {
      apiLogout();
      router.replace("/login");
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
      .catch(() => {
        if (alive) {
          setLoading(false);
          apiLogout();
          router.replace("/login");
        }
      });
    return () => {
      alive = false;
    };
  }, [router]);

  const logout = useCallback(() => {
    apiLogout();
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
